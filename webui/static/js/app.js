/* webui/static/js/app.js — client-side app logic.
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
// ═════════════════════════════════════════════════════════════════════════
var TK_SUFFIX_COLORS = {
  "3": "#ca8a04", "4": "#16a34a", "5": "#7c3aed",
  "6": "#be185d", "11": "#0369a1", "BDR": "#ea580c"
};
var TK_SUFFIX_LABELS = {
  "3": "ON — Ação Ordinária", "4": "PN — Ação Preferencial",
  "5": "PNA — Preferencial Classe A", "6": "PNB — Preferencial Classe B",
  "11": "UNIT — Units / FIIs / ETFs", "BDR": "BDR — Brazilian Depositary Receipts"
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
function tkSuffix(ticker) {
  var t = String(ticker == null ? '' : ticker).trim().toUpperCase();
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
    // company pages keep no main tab (the pre-2.0 convention — the
    // search box is their path; "company" matches no tab id, so the
    // tabs simply all read inactive).
  }
  var titleFor = '';
  var tabs = document.querySelectorAll('.main-tabs .main-tab');
  Array.prototype.forEach.call(tabs, function(a) {
    var on = a.getAttribute('data-tab') === active;
    a.classList.toggle('active', on);
    // [v2.0.6] aria-selected rides the same toggle (the a11y pass —
    // role=tab + aria-selected ship server-side in base.html).
    a.setAttribute('aria-selected', on ? 'true' : 'false');
    if (on) {
      a.setAttribute('aria-current', 'page');
      titleFor = a.getAttribute('data-title') || '';
    } else {
      a.removeAttribute('aria-current');
    }
  });
  // The page's <title> rides the tab (the swapped fragment carries no
  // <title>; htmx doesn't touch it for non-boosted swaps).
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
      var tabs = document.querySelectorAll('.main-tabs .main-tab');
      var t = tabs[parseInt(ev.key, 10) - 1];
      if (t) { ev.preventDefault(); t.click(); }
    } else if (ev.key === '/' && !ev.altKey && !ev.ctrlKey && !ev.metaKey) {
      var inp = document.querySelector('.search-box input');
      if (inp) { ev.preventDefault(); inp.focus(); }
    }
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
  'tab-options': 'options', 'tab-shareholders': 'shareholders',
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

// ═══ [WebUI v2.0.2] THE NO-RELOAD SUBTAB NAVIGATION ══════════════════════
// The 2.0.1 URL contract made every subtab click a FRAGMENT (company) or
// FULL-PAGE (mercado/macro) re-fetch: every switch re-rendered the partial,
// destroyed the panes' loaded state and re-calculated everything — the
// user's report ("pages are slower to load and calculating everything
// everytime, its slower than what it was"). The v2.0.2 contract: the
// subtab/family pills keep their real hrefs (bookmarks, middle/ctrl-click,
// no-JS) but a left click switches CLIENT-SIDE — the toolsFamilyNav
// pattern, one level deeper, on all three pages:
//   company partials: Alpine x-data subtab + bootCompanyTabs' loader
//   mercado: Alpine family+subtab + bootPageTabs' family loader
//   macro:   Alpine subtab + bootPageTabs' loadMacroSubtab
// The panes' _loaded state SURVIVES the switch (touring a tab's subtabs
// touches each payload once); back/forward walk the pushed URLs and
// re-apply the state (popstate); a cross-TAB pop fetches the fragment
// with ?sub= (the deep-link boot path — the same thing initCompanyPage
// does on a full load). The URL resolution rides the nav-catalog JSON
// island (base.html — rendered from webui/nav.py, the ONE home; no
// slug catalog is ever duplicated in JS). When anything is off (no
// catalog, no Alpine state, a partial from another tab) the interceptor
// declines and the plain href carries the click — the server renders
// the deep link (never a dead end).
function _navCatalog() {
  if (window._navCatalogCache !== undefined) return window._navCatalogCache;
  var el = document.getElementById('nav-catalog');
  var cat = null;
  if (el) { try { cat = JSON.parse(el.textContent); } catch (err) { cat = null; } }
  window._navCatalogCache = cat;
  return cat;
}

// Any webui path → {page: 'company'|'mercado'|'macro', ticker?, tab, sub,
// family?} with the INTERNAL ids (the island maps slugs AND legacy ids).
// null when the path isn't one of the three deep-nav pages.
function navResolve(path) {
  var cat = _navCatalog();
  if (!cat) return null;
  var seg = String(path || '').split('?')[0].split('/').filter(Boolean);
  if (seg[0] !== 'webui') return null;
  if (seg[1] === 'company' && seg[2]) {
    var tab = seg[3] ? (cat.company[seg[3]] || null) : null;
    return {
      page: 'company',
      ticker: seg[2].toUpperCase(),
      tab: tab ? tab.id : 'visao_geral',
      sub: tab ? ((tab.subs && seg[4] && tab.subs[seg[4]]) || tab.default || '') : ''
    };
  }
  if (seg[1] === 'mercado') {
    var fam = seg[2] ? (cat.mercado[seg[2]] || null) : null;
    var family = fam ? fam.id : (cat.mercado && cat.mercado.focus ? cat.mercado.focus.id : 'focus');
    return {
      page: 'mercado',
      family: family,
      sub: (fam && seg[3] && fam.subs && fam.subs[seg[3]]) ? fam.subs[seg[3]] : 'overview'
    };
  }
  if (seg[1] === 'macro') {
    return { page: 'macro', sub: (seg[2] && cat.macro && cat.macro[seg[2]]) || 'overview' };
  }
  return null;
}

// Set a reactive Alpine x-data key on an element (false when the state
// can't be reached — the caller then declines the client-side switch).
function _alpineSet(el, key, val) {
  try {
    if (window.Alpine && window.Alpine.$data && el) {
      var d = window.Alpine.$data(el);
      if (d && (key in d)) { d[key] = val; return true; }
    }
  } catch (err) { /* fall through */ }
  return false;
}

function _syncSubActive(root, attr, want) {
  Array.prototype.forEach.call(
    root.querySelectorAll('.subtab-nav a.subtab-btn, nav a.subtab-btn'),
    function(a) {
      var on = (a.getAttribute(attr) || '') === want;
      a.classList.toggle('active', on);
      a.setAttribute('aria-selected', on ? 'true' : 'false');   // [v2.0.6] a11y
    });
}

// Company: switch the CURRENT partial's subtab (false when the partial
// root or its Alpine state is missing).
function applyCompanySub(sub) {
  var tc = document.getElementById('tab-content');
  if (!tc) return false;
  var root = tc.querySelector('[data-subtab]');
  if (!root) return false;
  var want = sub || root.getAttribute('data-subtab') || '';
  if (!want) return false;
  if (!_alpineSet(root, 'subtab', want)) return false;
  root.setAttribute('data-subtab', want);
  _syncSubActive(root, 'data-nav-sub', want);
  // [v2.0.7] The client-side switch re-syncs #tab-content's own attrs
  // too (the fragment swaps never touch them — see syncTabContentAttrs).
  syncTabContentAttrs();
  return true;
}

// Mercado: family + subtab (all family panes live in the page root).
function applyMercadoState(family, sub) {
  var root = document.querySelector('.page-mercado');
  if (!root) return false;
  var fam = family || root.getAttribute('data-family') || 'focus';
  var sb = sub || 'overview';
  if (!_alpineSet(root, 'family', fam)) return false;
  _alpineSet(root, 'subtab', sb);
  root.setAttribute('data-family', fam);
  root.setAttribute('data-subtab', sb);
  Array.prototype.forEach.call(root.querySelectorAll('a.subtab-btn'), function(a) {
    var af = a.getAttribute('data-nav-family');
    var on = af ? af === fam
      : (a.getAttribute('data-nav-sub') || '') === sb;
    a.classList.toggle('active', on);
    a.setAttribute('aria-selected', on ? 'true' : 'false');   // [v2.0.6] a11y
  });
  return true;
}

// Macro: subtab only.
function applyMacroState(sub) {
  var root = document.querySelector('.page-macro');
  if (!root) return false;
  var sb = sub || 'overview';
  if (!_alpineSet(root, 'subtab', sb)) return false;
  root.setAttribute('data-subtab', sb);
  _syncSubActive(root, 'data-nav-sub', sb);
  return true;
}

// ═══ [v2.0.7] THE FLIGHT ABORT — one helper for every navigation ═══════
// The v2.0.6 nav lock covered only the htmx CLICKS (a new htmx flight
// aborts the previous one). The residual race the user kept hitting:
// a client-side subtab switch (deepNavApply — NO htmx request, so
// nothing aborted) while a #tab-content fragment flight was still
// out: the fragment landed LAST, swapped the OLD partial back in and
// ITS hx-push-url overwrote the deep URL — the page and the URL
// disagreed until F5. LAST-CLICK-WINS needs the abort on the
// client-side switches too: every surface (the lock below, deepNavApply,
// the popstate restore) kills the in-flight flight before applying.
var _navFlightXhr = null;
function navAbortFlight() {
  if (!_navFlightXhr) return;
  try { _navFlightXhr.abort(); } catch (err) { /* noop */ }
  _navFlightXhr = null;
}

// ONE entry: apply a resolved state, push the URL when asked. A company
// CROSS-TAB switch fetches the fragment with ?sub= (the deep-link boot
// path — #tab-content's data attrs re-sync so a later client-side
// switch inside the new tab reads honest state).
function deepNavApply(path, push) {
  var st = navResolve(path);
  if (!st) return false;
  // [v2.0.7] LAST-CLICK-WINS, the client-side half: kill any in-flight
  // #content/#tab-content fragment before switching — a late landing
  // would clobber the switch and push the wrong URL (the residual
  // "F5 fixes it" race; see navAbortFlight above).
  navAbortFlight();
  if (st.page === 'company') {
    var tc = document.getElementById('tab-content');
    if (!tc || !st.ticker) return false;
    var cur = tc.getAttribute('data-active-tab') || 'visao_geral';
    if (cur === st.tab && applyCompanySub(st.sub)) {
      if (push) history.pushState({ webuiNav: 1 }, '', path);
      syncCompanyTabs();
      bootCompanyTabs();
      return true;
    }
    if (typeof htmx !== 'undefined') {
      var url = '/api/webui/company/' + encodeURIComponent(st.ticker) +
                '/tab/' + encodeURIComponent(st.tab);
      if (st.sub) url += '?sub=' + encodeURIComponent(st.sub);
      if (push) history.pushState({ webuiNav: 1 }, '', path);
      tc.setAttribute('data-active-tab', st.tab);
      tc.setAttribute('data-subtab', st.sub || '');
      htmx.ajax('GET', url, '#tab-content');
      syncCompanyTabs();
      return true;
    }
    return false;
  }
  if (st.page === 'mercado') {
    if (!applyMercadoState(st.family, st.sub)) return false;
    if (push) history.pushState({ webuiNav: 1 }, '', path);
    bootPageTabs();
    return true;
  }
  if (st.page === 'macro') {
    if (!applyMacroState(st.sub)) return false;
    if (push) history.pushState({ webuiNav: 1 }, '', path);
    bootPageTabs();
    return true;
  }
  return false;
}

// ═══ [v2.0.7] THE DEAD-BACK FALLBACK ═══════════════════════════════════
// popstate to a deep URL whose page family ISN'T mounted (a main-tab
// htmx swap replaced #content — e.g. Mercado → Dashboard → BACK): the
// old handler did nothing when deepNavApply returned false, leaving the
// URL on one page and the screen on another — "just F5 fixes". The
// fallback: fetch the URL, lift #content out of the full page, swap it
// in, and re-run the SAME boot an htmx settle runs (the synthetic
// afterSettle below). The last resort is a plain reload.
// [v2.0.8] The restore is a TRACKED FLIGHT — the external review's
// race finding: two rapid Back/Forward steps started two untracked
// fetches, and the OLDER response could land last, leaving the page
// showing the previous step's content under the newest URL. Each
// restore bumps a token; a superseded flight renders nothing, and the
// render also verifies the URL still matches before swapping #content.
var _navRestoreGen = 0;
function navRestorePage(path) {
  var gen = ++_navRestoreGen;
  fetch(path, { headers: { 'HX-Request': 'true' }, credentials: 'same-origin' })
    .then(function(r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.text();
    })
    .then(function(html) {
      if (gen !== _navRestoreGen) return;          // superseded restore
      if (location.pathname !== path) return;        // user moved on
      var doc = new DOMParser().parseFromString(html, 'text/html');
      var fresh = doc.querySelector('#content');
      var cur = document.querySelector('#content');
      if (!fresh || !cur) { if (gen === _navRestoreGen) location.replace(path); return; }
      destroyChartsIn(cur);
      closeSyncStreamsIn(cur);
      cur.replaceWith(fresh);
      // htmx must wire the fresh nodes' hx-* attributes (a manual
      // replaceWith skips htmx's own processing).
      if (typeof htmx !== 'undefined' && htmx.process) {
        try { htmx.process(fresh); } catch (err) { /* noop */ }
      }
      // The boot pass an htmx settle would have run (the listener
      // ignores the event's payload — it just re-boots everything).
      document.body.dispatchEvent(
        new CustomEvent('htmx:afterSettle', { bubbles: true }));
    })
    .catch(function() {
      if (gen === _navRestoreGen) location.replace(path);
    });
}

// The delegated interceptor: left clicks on the deep-nav pills switch
// client-side; modifier/middle clicks fall through to the plain href
// (open in a new tab — the deep link rides along).
function initDeepNav() {
  if (window._deepNavBooted) return;
  window._deepNavBooted = true;
  document.body.addEventListener('click', function(e) {
    if (e.defaultPrevented) return;
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.button === 1) return;
    var a = e.target && e.target.closest
      ? e.target.closest('a.subtab-btn[data-nav-sub], a.subtab-btn[data-nav-family]')
      : null;
    if (!a) return;
    if (!a.closest('.page-company, .page-mercado, .page-macro')) return;
    var href = a.getAttribute('href') || '';
    if (href.indexOf('/webui/') !== 0) return;
    if (deepNavApply(href, true)) e.preventDefault();
  });
  // Back/forward between the deep URLs. htmx's own states ({htmx:true})
  // restore their fragments by themselves — the handler only re-applies
  // OUR states (and best-effort on a null state: the initial entry).
  // [v2.0.7] A state whose page family isn't mounted anymore falls to
  // navRestorePage — the back button can no longer strand the URL.
  window.addEventListener('popstate', function(e) {
    if (e.state && e.state.htmx) return;
    // [v2.0.8] The tools/carteira OWN states ({webuiNav:'self'}) —
    // their popstate handlers apply the state client-side; the old
    // null-state catch-all re-fetched the whole page under them.
    if (e.state && e.state.webuiNav === 'self') return;
    if (!e.state || e.state.webuiNav) {
      if (!deepNavApply(location.pathname, false)) navRestorePage(location.pathname);
    }
  });
  try { history.replaceState({ webuiNav: 1 }, '', location.href); } catch (err) { /* noop */ }
}

// ═══ [v2.0.6] THE ACCESSIBILITY PASS (the roadmap's "role=tab /
// aria-selected on tab buttons, keyboard nav" item) ══════════════════════
// The main tab bar + the company tab bar carry the roles server-side
// (base.html / company.html); the subtab pills get theirs HERE (the
// navs render in 12 templates — one boot pass beats 12 edits, and the
// aria-selected state stays honest wherever the ACTIVE class is toggled:
// syncMainTabs, syncCompanyTabs, _syncSubActive and applyMercadoState
// all write both). The keyboard half is ONE roving listener for every
// [role=tablist]: ←/→ walk the tabs (selection follows focus — the
// links click through the same no-reload paths a real click takes),
// Home/End jump to the ends.
function ariaTabbars() {
  Array.prototype.forEach.call(
    document.querySelectorAll('.subtab-nav, .val-subnav'),
    function(nav) {
      nav.setAttribute('role', 'tablist');
      Array.prototype.forEach.call(
        nav.querySelectorAll('a.subtab-btn'),
        function(a) {
          a.setAttribute('role', 'tab');
          a.setAttribute('aria-selected',
            a.classList.contains('active') ? 'true' : 'false');
        });
    });
}

function initTabLists() {
  if (window._tabListsBooted) return;
  window._tabListsBooted = true;
  ariaTabbars();
  document.body.addEventListener('keydown', function(e) {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    var k = e.key;
    if (k !== 'ArrowLeft' && k !== 'ArrowRight' &&
        k !== 'Home' && k !== 'End') return;
    var tab = e.target && e.target.closest
      ? e.target.closest('[role="tab"]') : null;
    if (!tab) return;
    var list = tab.closest('[role="tablist"]');
    if (!list) return;
    var tabs = Array.prototype.filter.call(
      list.querySelectorAll('[role="tab"]'),
      function(t) { return !t.disabled && t.offsetParent !== null; });
    var i = tabs.indexOf(tab);
    if (i < 0) return;
    var next = k === 'Home' ? 0
      : k === 'End' ? tabs.length - 1
      : k === 'ArrowRight' ? (i + 1) % tabs.length
      : (i - 1 + tabs.length) % tabs.length;
    var t = tabs[next];
    if (!t) return;
    e.preventDefault();
    t.focus();
    t.click();
  });
}

// ═══ [v2.0.6] THE PANE-LOADING TICKER (the roadmap's "loading
// indicators" item) ════════════════════════════════════════════════════
// Every pane placeholder (partials/_pane_loading.html — the include the
// tab partials + the macro/mercado pages ship) carries a
// .pane-loading-elapsed span; this ONE 1s interval stamps each on first
// sight (fetch start ≈ boot time) and keeps a live "12s" counter while
// the engine builds. The placeholder dies with the payload render, so
// an idle second is one cheap querySelector — and the user watching a
// slow first build sees WORK, not a dead "Carregando…".
// [v2.0.7] THE STUCK-WATCHDOG joins the same tick — the user's report
// ("some pages even after fully loaded still displaying carregando,
// it disappears only after f5"): a pane whose fetch never resolves
// (a hung engine build, a dropped promise, a silently no-oped loader)
// counted forever with no way out but F5. A placeholder that stays
// LIVE for 180s is declared stuck and replaced by an honest error card
// with a Tentar novamente button (paneRetryBoot below clears the
// pane's guards and re-boots its loader). Only VISIBLE placeholders
// count — a hidden pane's loader hasn't been asked anything yet, and
// its clock resets when it becomes visible (data-t0 dies with the
// hiding, so the counter always measures THIS load, not page age).
var PANE_STUCK_S = 180;
function paneTickerTick() {
  var els = document.querySelectorAll('.pane-loading-elapsed');
  for (var i = 0; i < els.length; i++) {
    var el = els[i];
    var box = el.closest ? el.closest('.pane-loading') : null;
    if (!box || box.offsetParent === null) {
      // Hidden: not loading for the user — reset the clock so a later
      // visit counts its own fetch, not the page's age.
      el.removeAttribute('data-t0');
      el.textContent = '';
      el._lastS = -1;
      continue;
    }
    if (!el.getAttribute('data-t0')) el.setAttribute('data-t0', String(Date.now()));
    var s = Math.max(0, Math.round((Date.now() - Number(el.getAttribute('data-t0'))) / 1000));
    if (s >= PANE_STUCK_S) { paneStuckCard(el, s); continue; }
    if (el._lastS !== s) { el._lastS = s; el.textContent = s + 's'; }
  }
}
// The stuck card — replaces the whole pane (the placeholder is all a
// not-yet-loaded pane has) with the error + the retry button. The pane
// is the placeholder's own parent (the tab-* and home-* panes both
// include _pane_loading.html as a direct child).
// [v2.0.8] paneOf — #tab-content is NOT a pane: it is the whole
// company-tab content shell, and the old closest() match could wipe
// the entire tab when a placeholder sat directly inside it with no
// pane of its own (the external review's caveat — the fallback is the
// placeholder's own parent, never the shell).
function paneOf(node) {
  if (!node || !node.closest) return null;
  var pane = node.closest('[id^="tab-"], [id^="home-"]');
  if (pane && pane.id === 'tab-content') {
    // [v2.0.9] The external review round's dead-retry finding: the
    // stuck card REPLACES the .pane-loading element, so the old
    // closest('.pane-loading') read NULL on the retry click (a
    // TypeError killed the handler before it did anything). The
    // .pane-stuck card carries the same parent lookup now.
    var box = node.closest('.pane-loading') || node.closest('.pane-stuck');
    return box ? box.parentElement : null;
  }
  return pane || null;
}
function paneStuckCard(el, s) {
  var box = el.closest('.pane-loading');
  var pane = box ? paneOf(box) : null;
  if (!pane) return;
  // [v2.0.8] Invalidate the flight the card is giving up on — a late
  // response must not render into the card (the retry, or any newer
  // load, bumps the pane's token; see the loaders' gen guards).
  pane._gen = (pane._gen || 0) + 1;
  var min = Math.floor(s / 60);
  pane.innerHTML =
    '<div class="error pane-stuck" role="alert">' +
    'O carregamento não terminou em ' + (min > 0 ? min + ' min' : s + ' s') +
    ' — a resposta pode ter se perdido.' +
    '<button type="button" class="pane-retry" data-pane-retry>⟳ Tentar novamente</button>' +
    '</div>';
}
// The retry: clear the pane's loader guards (the _loaded/_loading flags
// live on the element) and re-boot the same loaders a fresh settle
// would (idempotent — only the cleared pane actually re-fetches). The
// Painel's three panes have their own single-flight guard instead.
document.body.addEventListener('click', function(e) {
  var btn = e.target && e.target.closest
    ? e.target.closest('[data-pane-retry]') : null;
  if (!btn) return;
  var pane = paneOf(btn);
  if (pane) {
    pane._loaded = false;
    pane._loading = false;
    // [v2.0.8] The retry INVALIDATES the flight it gave up on — the
    // original fetch is still running server-side and its late
    // response must not clobber the retried one (the gen guards in
    // the loaders drop it).
    pane._gen = (pane._gen || 0) + 1;
  } else {
    return;
  }
  // [v2.1.0] THE GRID PAINEL — the three section panes are ONE grid now
  // (#home-grid); the legacy ids stay recognized (a same-process no-
  // reload arrival of the OLD pane ids reboots the grid too).
  if (pane.id === 'home-grid' || pane.id === 'home-kpis' ||
      pane.id === 'home-tickers' || pane.id === 'home-cards') {
    if (typeof _homeReq !== 'undefined') _homeReq = null;   // allow re-entry
    if (typeof window.loadHomeData === 'function') window.loadHomeData();
    return;
  }
  // [v2.0.9] The external review round's second half: when the stuck
  // thing was the COMPANY TAB SHELL itself (the htmx fragment that
  // fills #tab-content never landed), booting the panes boots NOTHING
  // — there are no panes yet. Re-request the fragment instead (the
  // shell's own data attrs rebuild the URL); the honest fallback is
  // the full reload.
  if (pane.id === 'tab-content') {
    var tkk = pane.getAttribute('data-ticker');
    var tb = pane.getAttribute('data-active-tab');
    var sb = pane.getAttribute('data-subtab');
    if (tkk && tb && window.htmx && htmx.ajax) {
      var fragUrl = '/api/webui/company/' + encodeURIComponent(tkk) +
                    '/tab/' + encodeURIComponent(tb) +
                    (sb ? '?sub=' + encodeURIComponent(sb) : '');
      htmx.ajax('GET', fragUrl, {target: '#tab-content', swap: 'innerHTML'});
      return;
    }
    location.reload();
    return;
  }
  bootCompanyTabs();
  bootPageTabs();
});
function initPaneTicker() {
  if (window._paneTickerBooted) return;
  window._paneTickerBooted = true;
  paneTickerTick();
  window.setInterval(paneTickerTick, 1000);
}

// ═══ [v2.0.7] THE SEARCH DROPDOWN'S KEYBOARD HALF (the roadmap's
// "Accessibility — the remaining half": the arrow keys only walked the
// picker's own suggestions today) ═════════════════════════════════════
// ↓/↑ walk the results (wrapping through the input itself), Enter
// follows the focused result, Esc closes the dropdown. The results are
// HTMX-swapped <a> rows (partials/search_results.html) — the walk
// targets them live, so it works against every swap the 300ms debounce
// brings. The input is shell-level (base.html topbar — never swapped),
// so ONE listener on it is enough; the keys are delegated from the
// document (the input itself never re-renders).
function initSearchKeyboard() {
  if (window._searchKbBooted) return;
  window._searchKbBooted = true;
  document.addEventListener('keydown', function(e) {
    var inp = document.querySelector('.search-box input');
    if (!inp) return;
    // The walk runs from the INPUT and from the focused RESULT rows
    // alike (the arrows must keep walking after the first ↓ moves
    // focus off the input — the event's target becomes the link).
    var inResults = e.target && e.target.closest
      ? !!e.target.closest('#search-results') : false;
    if (e.target !== inp && !inResults) return;
    var box = document.getElementById('search-results');
    if (!box) return;
    var links = Array.prototype.slice.call(box.querySelectorAll('a'));
    if (e.key === 'Escape') {
      e.preventDefault();
      box.innerHTML = '';
      inp.focus();
      return;
    }
    if (!links.length) return;
    var idx = links.indexOf(document.activeElement);   // -1 = focus on input
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      var n = links.length + 1;                        // +1: the input slot
      var next = e.key === 'ArrowDown' ? (idx + 1) % n
                                     : (idx - 1 + n) % n;
      if (next === links.length) inp.focus();
      else links[next].focus();
    } else if (e.key === 'Enter') {
      if (idx >= 0) { e.preventDefault(); links[idx].click(); }
    }
  });
}

// ═══ [v2.0.7] THE CHART CANVASES' ARIA HALF (the roadmap's other
// remaining a11y item — "aria-labels on the charts: canvas has no text
// for screen readers") ════════════════════════════════════════════════
// Every canvas that appears (a pane render, an HTMX swap, the visão
// geral chart) gets role="img" + aria-label read from its section's
// own title (.chart-header .reg-title — every chart section carries
// one). ONE MutationObserver on #content covers every render path
// without touching the dozen renderer functions.
function chartA11yTag(canvas) {
  if (!canvas || canvas.getAttribute('aria-label')) return;
  // The SECTION first (the title sits in the section's own header — the
  // .chart-container is a bare inner wrapper with no title inside it).
  var section = canvas.closest ? canvas.closest('.chart-section') : null;
  if (!section && canvas.closest) section = canvas.closest('.chart-container');
  var title = section ? section.querySelector('.reg-title, .chart-title, .chart-header') : null;
  var label = (title && title.textContent ? title.textContent : '').trim();
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', label ? ('Gráfico: ' + label) : 'Gráfico de dados');
}
function initChartA11y() {
  if (window._chartA11yBooted) return;
  window._chartA11yBooted = true;
  var tagAll = function(root) {
    if (!root || !root.querySelectorAll) return;
    if (root.tagName === 'CANVAS') chartA11yTag(root);
    Array.prototype.forEach.call(root.querySelectorAll('canvas'), chartA11yTag);
  };
  tagAll(document.body);
  if (typeof MutationObserver === 'undefined') return;
  var mo = new MutationObserver(function(muts) {
    for (var i = 0; i < muts.length; i++) {
      var m = muts[i];
      for (var j = 0; j < m.addedNodes.length; j++) tagAll(m.addedNodes[j]);
    }
  });
  mo.observe(document.body, { childList: true, subtree: true });
}

// ── Candlestick chart ──
// [v1.5] Range buttons are data-driven (tab_visao_geral.html renders
// #price-range-bar; one delegated listener in initApp dispatches here —
// the old inline onclick="loadCandlestick('{{ ticker }}',…)" interpolated
// the ticker into a JS-in-attribute context).
var _candleAbort = null;
window.loadCandlestick = function(ticker, range) {
  var canvas = document.getElementById('price-chart');
  if (!canvas) return;
  var bar = document.getElementById('price-range-bar');
  (bar || document).querySelectorAll('.range-btn').forEach(function(btn) { btn.classList.toggle('active', btn.dataset.range === range); });
  var wrap = document.getElementById('price-chart-wrap') || canvas.parentElement;
  var msg = document.getElementById('price-chart-msg');
  if (msg) msg.innerHTML = '';
  if (wrap) wrap.style.opacity = '0.5';
  // [v1.5] Abort the previous range fetch — a slow 1M response used to be
  // able to overwrite a newer 5A one (last-write-wins race).
  if (_candleAbort) { try { _candleAbort.abort(); } catch (e) { /* noop */ } }
  _candleAbort = (typeof AbortController !== 'undefined') ? new AbortController() : null;
  fetch('/api/webui/company/' + encodeURIComponent(ticker) + '/candlestick?range=' + encodeURIComponent(range),
        _candleAbort ? { signal: _candleAbort.signal } : undefined)
    .then(function(r) { return r.json(); })
    .then(function(data) {
      if (wrap) wrap.style.opacity = '1';
      // [v1.5] Errors render in the SIBLING #price-chart-msg node. The old
      // path did container.innerHTML = …, DELETING the canvas — after one
      // error every later range click found no #price-chart until reload.
      var text = data._error || (!data.labels || data.labels.length === 0 ? 'Sem dados de cotação.' : '');
      if (text) {
        if (msg) msg.innerHTML = '<div class="error">' + esc(text) + '</div>';
        return;
      }
      renderCandlestick(canvas, ticker, data);
    })
    .catch(function(err) {
      if (err && err.name === 'AbortError') return;
      if (wrap) wrap.style.opacity = '1';
      if (msg) msg.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
};

function renderCandlestick(canvas, ticker, data) {
  if (canvas._chart) canvas._chart.destroy();
  var th = chartTheme();
  var UP = '#22c55e', DOWN = '#ef4444';
  var ohlc = data.ohlc || [];
  var bodyData = data.body_data || [];
  var maColors = { MA20: '#facc15', MA50: '#fb923c', MA100: '#ec4899', MA200: '#ef4444' };

  // Ticker dataset FIRST (so it appears first in legend), then MAs
  var tickerDataset = {
    type: 'bar', label: 'Preço', data: bodyData,
    backgroundColor: function(ctx) { var d = ohlc[ctx.dataIndex]; return d ? (d.c >= d.o ? UP : DOWN) : UP; },
    borderColor: function(ctx) { var d = ohlc[ctx.dataIndex]; return d ? (d.c >= d.o ? UP : DOWN) : UP; },
    borderWidth: 0, barPercentage: 0.7, categoryPercentage: 1.0, order: 3
  };
  var maDatasets = ['ma20', 'ma50', 'ma100', 'ma200'].map(function(key) {
    var label = key.toUpperCase();
    return { type: 'line', label: label, data: data[key] || [], borderColor: maColors[label], borderWidth: 1.5, pointRadius: 0, tension: 0, fill: false, spanGaps: true, order: 1 };
  });

  canvas._chart = new Chart(canvas.getContext('2d'), {
    type: 'bar',
    data: { labels: data.labels, datasets: [tickerDataset].concat(maDatasets) },
    options: {
      responsive: true, maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      scales: {
        x: { grid: { color: th.grid }, ticks: { color: th.text, maxTicksLimit: 10, callback: function(v) { return fmtDate(this.getLabelForValue(v)); } } },
        y: { grid: { color: th.grid }, ticks: { color: th.text, callback: function(v) { return 'R$ ' + Number(v).toFixed(2).replace('.', ','); } }, title: { display: true, text: 'Preço (R$)' } }
      },
      plugins: {
        legend: { display: true, position: 'top' },
        tooltip: { callbacks: {
          label: function(ctx) { var d = ohlc[ctx.dataIndex]; if (!d) return ''; if (ctx.dataset.type === 'line') return ctx.dataset.label + ': R$ ' + Number(ctx.parsed.y).toFixed(2).replace('.', ','); return ticker + ' | O: ' + fmtBRL(d.o) + ' H: ' + fmtBRL(d.h) + ' L: ' + fmtBRL(d.l) + ' C: ' + fmtBRL(d.c); },
          title: function(i) { return fmtDate(i[0].label); }
        }},
        // [v2.0.7] Pan WITHOUT the shift modifier (the roadmap's mobile
        // item — "touch pan on charts"): the modifier keys don't exist
        // on touch, so the old shift-pan was mouse-only. Plain drag pans
        // horizontally now (mode 'x' keeps the vertical page scroll
        // free); wheel zoom stays behind ctrl, pinch works on touch.
        zoom: { pan: { enabled: true, mode: 'x' }, zoom: { wheel: { enabled: true, speed: 0.1, modifierKey: 'ctrl' }, pinch: { enabled: true }, mode: 'x' } }
      }
    },
    plugins: [{ id: 'candleWicks', beforeDatasetsDraw: function(chart) {
      var meta = chart.getDatasetMeta(0); if (!meta || !meta.data) return;
      var ctx = chart.ctx; ctx.save(); ctx.lineWidth = 1;
      for (var i = 0; i < meta.data.length; i++) { var bar = meta.data[i]; if (!bar) continue; var d = ohlc[i]; if (!d) continue;
        var x = bar.x; ctx.strokeStyle = d.c >= d.o ? UP : DOWN; ctx.beginPath(); ctx.moveTo(x, chart.scales.y.getPixelForValue(d.h)); ctx.lineTo(x, chart.scales.y.getPixelForValue(d.l)); ctx.stroke(); }
      ctx.restore();
    }}]
  });
  canvas._chart._ohlc = ohlc;
}

// ── Preço tab (Cotação subtab) ──
window.initPrecoTab = function(ticker) {
  // [v1.5 fix1] id renamed tab-preco → tab-cotacao (the pane follows the
  // tab-<sub> convention now; loadPrecoSubtab('cotacao') looked up
  // 'tab-cotacao' and silently no-opped → "Carregando…" forever).
  var tab = document.getElementById('tab-cotacao'); if (!tab) return;
  fetch('/api/webui/company/' + encodeURIComponent(ticker) + '/price-data?_t=' + Date.now()).then(function(r) { return r.json(); }).then(function(data) {
    if (data._error) { tab.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>'; return; }
    renderPrecoTab(tab, ticker, data);
  }).catch(function(err) { tab.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>'; });
};

function renderPrecoTab(tab, ticker, data) {
  var snap = data.snapshot || {}; var pr = data.period_returns || []; var ar = data.annual_returns || []; var hist = data.histogram || {};
  var html = '<div class="preco-grid">';
  html += '<div class="reg-table"><div class="reg-title">Geral</div><table class="price-table">';
  html += priceRow('Fechamento Anterior', snap.prior_close, pctVs(snap.prior_close, snap.current));
  html += priceRow('Abertura', snap.open, pctVs(snap.open, snap.current));
  html += priceRow('Atual', snap.current, null);
  html += '</table></div>';
  html += '<div class="reg-table"><div class="reg-title">Dia</div><table class="price-table">';
  html += priceRow('Variação (dia)', snap.daily_diff, snap.daily_pct);
  html += priceRow('Mínima (dia)', snap.intraday_low, pctVs(snap.intraday_low, snap.current));
  html += priceRow('Máxima (dia)', snap.intraday_high, pctVs(snap.intraday_high, snap.current));
  html += priceRow('Amplitude (dia)', snap.intraday_range, snap.intraday_range_pct);
  html += '</table></div>';
  html += '<div class="reg-table"><div class="reg-title">Range 52 Semanas — Mínima</div><table class="price-table">';
  html += priceRow('Mínima 52s', snap.low_52w, pctVs(snap.low_52w, snap.current));
  html += priceRow('Da Mínima', snap.from_52w_low, snap.from_52w_low_pct);
  html += '</table></div>';
  html += '<div class="reg-table"><div class="reg-title">Range 52 Semanas — Máxima</div><table class="price-table">';
  html += priceRow('Máxima 52s', snap.high_52w, pctVs(snap.high_52w, snap.current));
  html += priceRow('Até a Máxima', snap.to_52w_high, snap.to_52w_high_pct);
  html += '</table></div>';
  html += '<div class="reg-table"><div class="reg-title">Performance por Período</div><table class="price-table">';
  pr.forEach(function(p) { html += pctRow(p.label, p.return_pct); });
  html += '</table></div>';
  html += '<div class="reg-table"><div class="reg-title">Oscilações Anuais</div><table class="price-table">';
  ar.slice().reverse().forEach(function(a) { html += pctRow(String(a.year), a.return_pct); });
  html += '</table></div>';
  html += '</div>';
  if (hist && hist.bins) { html += '<div class="chart-section" style="margin-bottom: var(--space-5);"><div class="chart-header"><div class="reg-title">Histograma de Preço</div></div><div class="chart-container"><canvas id="histogram-chart"></canvas></div></div>'; }
  if (ar && ar.length > 0) { html += '<div class="chart-section"><div class="chart-header"><div class="reg-title">Início vs Fim</div></div><div class="chart-container"><canvas id="inicio-fim-chart"></canvas></div></div>'; }
  tab.innerHTML = html;
  if (hist && hist.bins) renderHistogram(hist, snap.current);
  if (ar && ar.length > 0) renderInicioFim(ar);
  // Close preco-charts div if it was opened
  // (already closed in the HTML above)
}

function priceRow(label, value, pct) { return '<tr><td>' + label + '</td><td class="val">' + fmtBRL(value) + '</td><td class="pct">' + fmtPctColored(pct) + '</td></tr>'; }
function pctRow(label, pct) { return '<tr><td>' + label + '</td><td class="val" colspan="2">' + fmtPctColored(pct) + '</td></tr>'; }
function pctVs(v, current) { if (v === null || v === undefined || current === null || current === undefined || v === 0) return null; return (current - v) / v; }
// [v1.5] pctVs FIXED — it returned (v − current)/current, i.e. the NEGATIVE
// daily change (a stock up 10% showed −9,09% in red two rows above a green
// +10% "Variação"). Now: change FROM the reference v TO current, divided by
// the reference — the standard convention.
function fmtPctColored(v) { if (v === null || v === undefined || isNaN(v)) return '<span class="muted">—</span>'; var pct = (v * 100).toFixed(2).replace('.', ',') + '%'; var color = v < 0 ? 'var(--color-danger)' : (v > 0 ? 'var(--color-success)' : 'var(--color-warning)'); return '<span style="color: ' + color + '">' + pct + '</span>'; }
// [v1.5] Zero renders YELLOW now (v1.4 spec: % positive green / negative
// red / zero yellow) — it was green, contradicting the Valuation tab.

function renderHistogram(hist, currentPrice) {
  var canvas = document.getElementById('histogram-chart'); if (!canvas) return; var th = chartTheme();
  if (canvas._chart) canvas._chart.destroy();
  // [v1.26.1] The bar holding the CURRENT price gets an outline —
  // the user asked to see where today's price sits inside the 10-year
  // distribution without a second series or an annotation. Bins carry
  // their [low, high] range, so the match is a simple containment scan
  // (the last matching bin wins: the top bin's high is the series max).
  // [v1.26.1 fix1] The outline is THEME-AWARE now: the v1.26.1 fixed
  // #ffffff vanished against the light theme's white background. The
  // theme's --text token (near-white on dark / near-black on light —
  // same cssVar mechanism the rest of the chart theming uses) keeps the
  // approved dark look AND stays high-contrast on the light theme,
  // against every bin color (blue→yellow→red).
  var hiIdx = -1;
  if (currentPrice !== null && currentPrice !== undefined && isFinite(Number(currentPrice))) {
    var cp = Number(currentPrice);
    for (var i = 0; i < hist.bins.length; i++) {
      var b = hist.bins[i];
      if (cp >= (b.low || 0) && cp <= (b.high || 0)) hiIdx = i;
    }
  }
  var hlColor = cssVar('--text') || th.text || '#ffffff';
  canvas._chart = new Chart(canvas.getContext('2d'), {
    type: 'bar',
    data: { labels: hist.bins.map(function(b) { return b.label; }), datasets: [{ label: 'Frequência', data: hist.bins.map(function(b) { return b.count; }), backgroundColor: hist.bins.map(function(b) { return b.color; }), borderColor: hist.bins.map(function(b, i) { return i === hiIdx ? hlColor : 'transparent'; }), borderWidth: hist.bins.map(function(b, i) { return i === hiIdx ? 2.5 : 0; }) }] },
    options: { responsive: true, maintainAspectRatio: false, scales: { x: { grid: { color: th.grid }, ticks: { color: th.text, maxTicksLimit: 15 } }, y: { grid: { color: th.grid }, ticks: { color: th.text }, title: { display: true, text: 'Pregões' } } }, plugins: { legend: { display: false }, tooltip: { callbacks: { afterLabel: function(it) { return it.dataIndex === hiIdx ? '← preço atual' : ''; } } } } }
  });
}

function renderInicioFim(ar) {
  var canvas = document.getElementById('inicio-fim-chart'); if (!canvas) return; var th = chartTheme();
  if (canvas._chart) canvas._chart.destroy();
  canvas._chart = new Chart(canvas.getContext('2d'), {
    type: 'line',
    data: { labels: ar.map(function(a) { return String(a.year); }), datasets: [
      { label: 'Início', data: ar.map(function(a) { return a.inicio; }), borderColor: '#22c55e', backgroundColor: '#22c55e', borderWidth: 2, pointRadius: 3, tension: 0.1, fill: false },
      { label: 'Fim', data: ar.map(function(a) { return a.fim; }), borderColor: '#ef4444', backgroundColor: '#ef4444', borderWidth: 2, pointRadius: 3, tension: 0.1, fill: false }
    ]},
    options: { responsive: true, maintainAspectRatio: false, scales: { x: { grid: { color: th.grid }, ticks: { color: th.text } }, y: { grid: { color: th.grid }, ticks: { color: th.text }, title: { display: true, text: 'Preço (R$)' } } }, plugins: { legend: { display: true, position: 'top' } } }
  });
}

// ── Indicadores subtab ──
window.initIndicadoresTab = function(ticker) {
  var tab = document.getElementById('tab-indicadores'); if (!tab) return;
  fetch('/api/webui/company/' + encodeURIComponent(ticker) + '/indicators?_t=' + Date.now()).then(function(r) { return r.json(); }).then(function(data) {
    if (data._error) { tab.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>'; return; }
    renderIndicadoresTab(tab, ticker, data);
  }).catch(function(err) { tab.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>'; });
};

function renderIndicadoresTab(tab, ticker, data) {
  var th = chartTheme(); var dates = data.dates || [];
  var html = '<div class="indicators-grid">';

  // Range selector
  html += '<div class="range-bar" id="ind-range-bar">';
  ['Tudo','10A','5A','1A','6M','3M','1M'].forEach(function(r) {
    html += '<button class="range-btn' + (r === '1A' ? ' active' : '') + '" data-range="' + r + '">' + r + '</button>';
  });
  html += '</div>';

  // [v1.26.1] Every indicator card is COLLAPSIBLE (open by default) —
  // indChartCard builds the header + toggle button; the delegated
  // handler below flips .collapsed (CSS hides .chart-container).
  html += indChartCard('RSI (14)', 'rsi-chart');
  html += indChartCard('MACD (12/26/9)', 'macd-chart');
  html += indChartCard('Stochastic (14/3)', 'stoch-chart');
  html += indChartCard('OBV', 'obv-chart');
  if (data.adx) html += indChartCard('ADX (14)', 'adx-chart');
  if (data.cci) html += indChartCard('CCI (20)', 'cci-chart');
  if (data.williams_r) html += indChartCard('Williams %R (14)', 'williams-chart');

  html += '</div>';
  tab.innerHTML = html;

  // [v1.26.1] Delegated collapse toggle (whole header clickable — the
  // ▾/▸ button is the visible affordance; aria-expanded tracks state).
  if (!tab._collapseInit) {
    tab._collapseInit = true;
    tab.addEventListener('click', function(e) {
      var head = e.target.closest ? e.target.closest('.collapsible-chart > .chart-header') : null;
      if (!head) return;
      var card = head.parentNode;
      var closed = card.classList.toggle('collapsed');
      var btn = head.querySelector('.chart-collapse-btn');
      if (btn) btn.setAttribute('aria-expanded', String(!closed));
    });
  }

  // Store full data for range filtering
  tab._indData = data;

  // Render all charts
  renderIndicatorCharts(data, '1A');

  // Range selector handler
  document.getElementById('ind-range-bar').addEventListener('click', function(e) {
    if (e.target.classList.contains('range-btn')) {
      var range = e.target.dataset.range;
      document.querySelectorAll('#ind-range-bar .range-btn').forEach(function(b) { b.classList.toggle('active', b === e.target); });
      renderIndicatorCharts(tab._indData, range);
    }
  });
}

// [v1.26.1] Collapsible indicator card markup — open by default; the
// header (title + chevron button) toggles .collapsed on the card.
function indChartCard(title, canvasId) {
  return '<div class="chart-section collapsible-chart"><div class="chart-header"><div class="reg-title">' + title + '</div>' +
         '<button type="button" class="chart-collapse-btn" aria-expanded="true" aria-label="Recolher gráfico" title="Recolher/expandir">▾</button></div>' +
         '<div class="chart-container"><canvas id="' + canvasId + '"></canvas></div></div>';
}

function renderIndicatorCharts(data, range) {
  var th = chartTheme();
  var dates = data.dates || [];
  var n = RANGE_DAYS[range] ?? 252;
  if (n === 0 || n >= dates.length) n = dates.length;
  var d = dates.slice(-n);

  function slice(arr) { return arr ? arr.slice(-n) : []; }
  function xTicks() { return { color: th.text, maxTicksLimit: 8, callback: function(v) { return fmtDate(this.getLabelForValue(v)); } }; }

  // RSI with 30/70 reference lines
  var rsiCanvas = document.getElementById('rsi-chart');
  if (rsiCanvas) { if (rsiCanvas._chart) rsiCanvas._chart.destroy();
    rsiCanvas._chart = new Chart(rsiCanvas.getContext('2d'), {
      type: 'line',
      data: { labels: d, datasets: [
        { label: 'RSI', data: slice(data.rsi), borderColor: '#3b82f6', borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false },
        { label: 'Sobrevenda (30)', data: Array(n).fill(30), borderColor: '#ef4444', borderWidth: 1, borderDash: [4,4], pointRadius: 0, fill: false },
        { label: 'Sobrecompra (70)', data: Array(n).fill(70), borderColor: '#22c55e', borderWidth: 1, borderDash: [4,4], pointRadius: 0, fill: false }
      ]},
      options: { responsive: true, maintainAspectRatio: false, scales: { x: { grid: { color: th.grid }, ticks: xTicks() }, y: { grid: { color: th.grid }, ticks: { color: th.text }, min: 0, max: 100 } }, plugins: { legend: { display: true, position: 'top' }, tooltip: { callbacks: { title: function(i) { return fmtDate(i[0].label); } } } } }
    });
  }

  // MACD
  var macdCanvas = document.getElementById('macd-chart');
  if (macdCanvas) { if (macdCanvas._chart) macdCanvas._chart.destroy();
    macdCanvas._chart = new Chart(macdCanvas.getContext('2d'), {
      type: 'bar',
      data: { labels: d, datasets: [
        { type: 'bar', label: 'Histograma', data: slice(data.macd_histogram), backgroundColor: slice(data.macd_histogram).map(function(v) { return v !== null && v < 0 ? '#ef4444' : '#22c55e'; }), borderWidth: 0, order: 3 },
        { type: 'line', label: 'MACD', data: slice(data.macd_line), borderColor: '#3b82f6', borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false, order: 1 },
        { type: 'line', label: 'Signal', data: slice(data.signal_line), borderColor: '#f59e0b', borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false, order: 2 }
      ]},
      options: { responsive: true, maintainAspectRatio: false, scales: { x: { grid: { color: th.grid }, ticks: xTicks() }, y: { grid: { color: th.grid }, ticks: { color: th.text } } }, plugins: { legend: { display: true, position: 'top' }, tooltip: { callbacks: { title: function(i) { return fmtDate(i[0].label); } } } } }
    });
  }

  // Stochastic with 20/80 reference lines
  var stochCanvas = document.getElementById('stoch-chart');
  if (stochCanvas) { if (stochCanvas._chart) stochCanvas._chart.destroy();
    stochCanvas._chart = new Chart(stochCanvas.getContext('2d'), {
      type: 'line',
      data: { labels: d, datasets: [
        { label: '%K', data: slice(data.k_line), borderColor: '#3b82f6', borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false },
        { label: '%D', data: slice(data.d_line), borderColor: '#f59e0b', borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false },
        { label: 'Sobrevenda (20)', data: Array(n).fill(20), borderColor: '#ef4444', borderWidth: 1, borderDash: [4,4], pointRadius: 0, fill: false },
        { label: 'Sobrecompra (80)', data: Array(n).fill(80), borderColor: '#22c55e', borderWidth: 1, borderDash: [4,4], pointRadius: 0, fill: false }
      ]},
      options: { responsive: true, maintainAspectRatio: false, scales: { x: { grid: { color: th.grid }, ticks: xTicks() }, y: { grid: { color: th.grid }, ticks: { color: th.text }, min: 0, max: 100 } }, plugins: { legend: { display: true, position: 'top' }, tooltip: { callbacks: { title: function(i) { return fmtDate(i[0].label); } } } } }
    });
  }

  // OBV
  var obvCanvas = document.getElementById('obv-chart');
  if (obvCanvas) { if (obvCanvas._chart) obvCanvas._chart.destroy();
    obvCanvas._chart = new Chart(obvCanvas.getContext('2d'), {
      type: 'line',
      data: { labels: d, datasets: [{ label: 'OBV', data: slice(data.obv), borderColor: '#a855f7', borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false }] },
      options: { responsive: true, maintainAspectRatio: false, scales: { x: { grid: { color: th.grid }, ticks: xTicks() }, y: { grid: { color: th.grid }, ticks: { color: th.text } } }, plugins: { legend: { display: false }, tooltip: { callbacks: { title: function(i) { return fmtDate(i[0].label); } } } } }
    });
  }

  // ADX with 25 reference line
  var adxCanvas = document.getElementById('adx-chart');
  if (adxCanvas && data.adx) { if (adxCanvas._chart) adxCanvas._chart.destroy();
    adxCanvas._chart = new Chart(adxCanvas.getContext('2d'), {
      type: 'line',
      data: { labels: d, datasets: [
        { label: 'ADX', data: slice(data.adx), borderColor: '#0d9488', borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false },
        { label: 'Tendência (25)', data: Array(n).fill(25), borderColor: '#f59e0b', borderWidth: 1, borderDash: [4,4], pointRadius: 0, fill: false }
      ]},
      options: { responsive: true, maintainAspectRatio: false, scales: { x: { grid: { color: th.grid }, ticks: xTicks() }, y: { grid: { color: th.grid }, ticks: { color: th.text }, min: 0, max: 60 } }, plugins: { legend: { display: true, position: 'top' }, tooltip: { callbacks: { title: function(i) { return fmtDate(i[0].label); } } } } }
    });
  }

  // CCI with +/-100 reference lines
  var cciCanvas = document.getElementById('cci-chart');
  if (cciCanvas && data.cci) { if (cciCanvas._chart) cciCanvas._chart.destroy();
    cciCanvas._chart = new Chart(cciCanvas.getContext('2d'), {
      type: 'line',
      data: { labels: d, datasets: [
        { label: 'CCI', data: slice(data.cci), borderColor: '#ec4899', borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false },
        { label: '+100', data: Array(n).fill(100), borderColor: '#22c55e', borderWidth: 1, borderDash: [4,4], pointRadius: 0, fill: false },
        { label: '-100', data: Array(n).fill(-100), borderColor: '#ef4444', borderWidth: 1, borderDash: [4,4], pointRadius: 0, fill: false }
      ]},
      options: { responsive: true, maintainAspectRatio: false, scales: { x: { grid: { color: th.grid }, ticks: xTicks() }, y: { grid: { color: th.grid }, ticks: { color: th.text } } }, plugins: { legend: { display: true, position: 'top' }, tooltip: { callbacks: { title: function(i) { return fmtDate(i[0].label); } } } } }
    });
  }

  // Williams %R with -20/-80 reference lines (0 to -100 scale)
  var williamsCanvas = document.getElementById('williams-chart');
  if (williamsCanvas && data.williams_r) { if (williamsCanvas._chart) williamsCanvas._chart.destroy();
    williamsCanvas._chart = new Chart(williamsCanvas.getContext('2d'), {
      type: 'line',
      data: { labels: d, datasets: [
        { label: 'Williams %R', data: slice(data.williams_r), borderColor: '#6366f1', borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false },
        { label: 'Sobrecompra (-20)', data: Array(n).fill(-20), borderColor: '#22c55e', borderWidth: 1, borderDash: [4,4], pointRadius: 0, fill: false },
        { label: 'Sobrevenda (-80)', data: Array(n).fill(-80), borderColor: '#ef4444', borderWidth: 1, borderDash: [4,4], pointRadius: 0, fill: false }
      ]},
      options: { responsive: true, maintainAspectRatio: false, scales: { x: { grid: { color: th.grid }, ticks: xTicks() }, y: { grid: { color: th.grid }, ticks: { color: th.text }, min: -100, max: 0 } }, plugins: { legend: { display: true, position: 'top' }, tooltip: { callbacks: { title: function(i) { return fmtDate(i[0].label); } } } } }
    });
  }
}

// ── Volatilidade subtab ──
window.initVolatilidadeTab = function(ticker) {
  var tab = document.getElementById('tab-volatilidade'); if (!tab) return;
  fetch('/api/webui/company/' + encodeURIComponent(ticker) + '/volatility?_t=' + Date.now()).then(function(r) { return r.json(); }).then(function(data) {
    if (data._error) { tab.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>'; return; }
    renderVolatilidadeTab(tab, ticker, data);
  }).catch(function(err) { tab.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>'; });
};

function renderVolatilidadeTab(tab, ticker, data) {
  var html = '<div class="indicators-grid">';

  // Range selector
  html += '<div class="range-bar" id="vol-range-bar">';
  ['Tudo','10A','5A','1A','6M','3M','1M'].forEach(function(r) { html += '<button class="range-btn' + (r === '1A' ? ' active' : '') + '" data-range="' + r + '">' + r + '</button>'; });
  html += '</div>';

  // Bollinger Bands chart
  html += '<div class="chart-section"><div class="chart-header"><div class="reg-title">Bollinger Bands (20, 2\u03c3)</div></div><div class="chart-container"><canvas id="bb-chart"></canvas></div></div>';
  // Rolling Volatility chart
  html += '<div class="chart-section"><div class="chart-header"><div class="reg-title">Volatilidade Anualizada (20d/60d/252d)</div></div><div class="chart-container"><canvas id="vol-chart"></canvas></div></div>';

  html += '</div>';
  tab.innerHTML = html;
  tab._volData = data;
  renderVolatilityCharts(data, '1A', ticker);

  document.getElementById('vol-range-bar').addEventListener('click', function(e) {
    if (e.target.classList.contains('range-btn')) {
      var range = e.target.dataset.range;
      document.querySelectorAll('#vol-range-bar .range-btn').forEach(function(b) { b.classList.toggle('active', b === e.target); });
      renderVolatilityCharts(tab._volData, range, ticker);
    }
  });
}

function renderVolatilityCharts(data, range, ticker) {
  var th = chartTheme(); var dates = data.dates || [];
  var n = RANGE_DAYS[range] ?? 252;
  if (n === 0 || n >= dates.length) n = dates.length;
  var d = dates.slice(-n);
  function slice(arr) { return arr ? arr.slice(-n) : []; }
  function xTicks() { return { color: th.text, maxTicksLimit: 8, callback: function(v) { return fmtDate(this.getLabelForValue(v)); } }; }

  // Bollinger Bands — Preço first, green area above M\u00e9dia, red below
  var bbCanvas = document.getElementById('bb-chart');
  if (bbCanvas) { if (bbCanvas._chart) bbCanvas._chart.destroy();
    bbCanvas._chart = new Chart(bbCanvas.getContext('2d'), {
      type: 'line',
      data: { labels: d, datasets: [
        { label: 'Pre\u00e7o', data: slice(data.closes), borderColor: '#0d9488', borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false, order: 0, spanGaps: true },
        { label: 'Superior', data: slice(data.bb_upper), borderColor: '#22c55e', borderWidth: 1, pointRadius: 0, tension: 0.1, fill: false, order: 1, spanGaps: true },
        { label: 'M\u00e9dia', data: slice(data.bb_middle), borderColor: '#f59e0b', borderWidth: 1, pointRadius: 0, tension: 0.1, fill: false, order: 2, spanGaps: true },
        { label: 'Inferior', data: slice(data.bb_lower), borderColor: '#ef4444', borderWidth: 1, pointRadius: 0, tension: 0.1, fill: false, order: 3, spanGaps: true }
      ]},
      options: { responsive: true, maintainAspectRatio: false, scales: { x: { grid: { color: th.grid }, ticks: xTicks() }, y: { grid: { color: th.grid }, ticks: { color: th.text, callback: function(v) { return 'R$ ' + Number(v).toFixed(2).replace('.', ','); } } } }, plugins: { legend: { display: true, position: 'top' }, tooltip: { callbacks: { title: function(i) { return fmtDate(i[0].label); } } } } },
      plugins: [{
        id: 'bbArea',
        beforeDatasetsDraw: function(chart) {
          var ctx = chart.ctx;
          var meta1 = chart.getDatasetMeta(1);
          var meta2 = chart.getDatasetMeta(2);
          var meta3 = chart.getDatasetMeta(3);
          if (!meta1 || !meta1.data || !meta2 || !meta2.data || !meta3 || !meta3.data) return;
          ctx.save();
          // Green: Superior to M\u00e9dia
          ctx.beginPath();
          for (var i = 0; i < meta1.data.length; i++) { var p = meta1.data[i]; if (!p) continue; if (i === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y); }
          for (var i = meta2.data.length - 1; i >= 0; i--) { var p = meta2.data[i]; if (!p) continue; ctx.lineTo(p.x, p.y); }
          ctx.closePath(); ctx.fillStyle = 'rgba(34,197,94,0.12)'; ctx.fill();
          // Red: M\u00e9dia to Inferior
          ctx.beginPath();
          for (var i = 0; i < meta2.data.length; i++) { var p = meta2.data[i]; if (!p) continue; if (i === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y); }
          for (var i = meta3.data.length - 1; i >= 0; i--) { var p = meta3.data[i]; if (!p) continue; ctx.lineTo(p.x, p.y); }
          ctx.closePath(); ctx.fillStyle = 'rgba(239,68,68,0.12)'; ctx.fill();
          ctx.restore();
        }
      }]
    });
  }

  // Rolling Volatility — Pre\u00e7o on right axis + vol lines
  var volCanvas = document.getElementById('vol-chart');
  if (volCanvas) { if (volCanvas._chart) volCanvas._chart.destroy();
    volCanvas._chart = new Chart(volCanvas.getContext('2d'), {
      type: 'line',
      data: { labels: d, datasets: [
        { label: 'Pre\u00e7o', data: slice(data.closes), borderColor: '#0d9488', borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false, yAxisID: 'y1', order: 0 },
        { label: 'Vol 20d', data: slice(data.vol_20d).map(function(v) { return v !== null ? v * 100 : null; }), borderColor: '#facc15', borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false, yAxisID: 'y', order: 1 },
        { label: 'Vol 60d', data: slice(data.vol_60d).map(function(v) { return v !== null ? v * 100 : null; }), borderColor: '#fb923c', borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false, yAxisID: 'y', order: 2 },
        { label: 'Vol 252d', data: slice(data.vol_252d).map(function(v) { return v !== null ? v * 100 : null; }), borderColor: '#ef4444', borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false, yAxisID: 'y', order: 3 }
      ]},
      options: { responsive: true, maintainAspectRatio: false, scales: { x: { grid: { color: th.grid }, ticks: xTicks() }, y: { position: 'left', grid: { color: th.grid }, ticks: { color: th.text, callback: function(v) { return Number(v).toFixed(0) + '%'; } }, title: { display: true, text: 'Volatilidade (%)' } }, y1: { position: 'right', grid: { drawOnChartArea: false }, ticks: { color: th.text, callback: function(v) { return 'R$ ' + Number(v).toFixed(2).replace('.', ','); } } } }, plugins: { legend: { display: true, position: 'top' }, tooltip: { callbacks: { title: function(i) { return fmtDate(i[0].label); } } } } }
    });
  }
}

// Volume bars chart (green = up day, red = down day)
// ── Volume subtab ──
window.initVolumeTab = function(ticker) {
  var tab = document.getElementById('tab-volume'); if (!tab) return;
  fetch('/api/webui/company/' + encodeURIComponent(ticker) + '/volume?_t=' + Date.now()).then(function(r) { return r.json(); }).then(function(data) {
    if (data._error) { tab.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>'; return; }
    renderVolumeTab(tab, ticker, data);
  }).catch(function(err) { tab.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>'; });
};

function renderVolumeTab(tab, ticker, data) {
  var html = '<div class="indicators-grid">';

  // Range selector
  html += '<div class="range-bar" id="vol-range-bar-vol">';
  ['Tudo','10A','5A','1A','6M','3M','1M'].forEach(function(r) { html += '<button class="range-btn' + (r === '1A' ? ' active' : '') + '" data-range="' + r + '">' + r + '</button>'; });
  html += '</div>';

  // Stats table
  var stats = data.stats || {};
  html += '<div class="reg-grid">';
  html += '<div class="reg-table"><div class="reg-title">Estatísticas de Volume</div><table class="price-table">';
  html += '<tr><td>Volume Médio</td><td class="val">' + fmtCompact(stats.avg_volume) + '</td><td class="pct">R$</td></tr>';
  html += '<tr><td>Volume Máximo</td><td class="val">' + fmtCompact(stats.max_volume) + '</td><td class="pct">R$</td></tr>';
  html += '<tr><td>Volume Mínimo</td><td class="val">' + fmtCompact(stats.min_volume) + '</td><td class="pct">R$</td></tr>';
  html += '<tr><td>Volume Atual</td><td class="val">' + fmtCompact(stats.latest_volume) + '</td><td class="pct">R$</td></tr>';
  html += '</table></div>';
  html += '<div class="reg-table"><div class="reg-title">Negócios</div><table class="price-table">';
  html += '<tr><td>Negócios (atual)</td><td class="val">' + (stats.latest_trades || 0).toLocaleString('pt-BR') + '</td><td class="pct">neg.</td></tr>';
  html += '<tr><td>Contratos (atual)</td><td class="val">' + fmtCompact(stats.latest_contracts) + '</td><td class="pct">qtd.</td></tr>';
  html += '</table></div>';
  html += '</div>';

  html += '<div class="chart-section"><div class="chart-header"><div class="reg-title">Volume Financeiro (R$)</div></div><div class="chart-container"><canvas id="volume-chart"></canvas></div></div>';
  html += '<div class="chart-section"><div class="chart-header"><div class="reg-title">Número de Negócios</div></div><div class="chart-container"><canvas id="trades-chart"></canvas></div></div>';
  html += '<div class="chart-section"><div class="chart-header"><div class="reg-title">Quantidade Negociada</div></div><div class="chart-container"><canvas id="contracts-chart"></canvas></div></div>';

  html += '</div>';
  tab.innerHTML = html;
  tab._volData = data;
  renderVolumeCharts(data, '1A', ticker);

  document.getElementById('vol-range-bar-vol').addEventListener('click', function(e) {
    if (e.target.classList.contains('range-btn')) {
      var range = e.target.dataset.range;
      document.querySelectorAll('#vol-range-bar-vol .range-btn').forEach(function(b) { b.classList.toggle('active', b === e.target); });
      renderVolumeCharts(tab._volData, range, ticker);
    }
  });
}

function fmtCompact(v) {
  if (v === null || v === undefined) return '\u2014';
  var abs = Math.abs(v);
  if (abs >= 1e9) return (v / 1e9).toFixed(2).replace('.', ',') + ' bi';
  if (abs >= 1e6) return (v / 1e6).toFixed(2).replace('.', ',') + ' mi';
  if (abs >= 1e3) return (v / 1e3).toFixed(2).replace('.', ',') + ' mil';
  return v.toFixed(0);
}

function renderVolumeCharts(data, range, ticker) {
  var th = chartTheme(); var dates = data.dates || [];
  var n = RANGE_DAYS[range] ?? 252;
  if (n === 0 || n >= dates.length) n = dates.length;
  var d = dates.slice(-n);
  function slice(arr) { return arr ? arr.slice(-n) : []; }
  function xTicks() { return { color: th.text, maxTicksLimit: 8, callback: function(v) { return fmtDate(this.getLabelForValue(v)); } }; }

  var volumes = slice(data.volumes);
  var closes = slice(data.closes);
  var opens = slice(data.opens);
  var volColors = volumes.map(function(v, i) { return closes[i] >= opens[i] ? '#22c55e' : '#ef4444'; });

  // Volume bars
  var volCanvas = document.getElementById('volume-chart');
  if (volCanvas) { if (volCanvas._chart) volCanvas._chart.destroy();
    volCanvas._chart = new Chart(volCanvas.getContext('2d'), {
      type: 'bar',
      data: { labels: d, datasets: [
        { label: 'Volume', data: volumes, backgroundColor: volColors, borderWidth: 0, yAxisID: 'y' },
        { type: 'line', label: 'Pre\u00e7o', data: closes, borderColor: '#0d9488', borderWidth: 1, pointRadius: 0, tension: 0.1, fill: false, yAxisID: 'y1' }
      ]},
      options: { responsive: true, maintainAspectRatio: false,
        scales: { x: { grid: { color: th.grid }, ticks: xTicks() },
          y: { position: 'left', grid: { color: th.grid }, ticks: { color: th.text, callback: function(v) { return fmtCompact(v); } }, title: { display: true, text: 'Volume (R$)' } },
          y1: { position: 'right', grid: { drawOnChartArea: false }, ticks: { color: th.text, callback: function(v) { return 'R$ ' + Number(v).toFixed(2).replace('.', ','); } } } },
        plugins: { legend: { display: true, position: 'top' }, tooltip: { callbacks: { title: function(i) { return fmtDate(i[0].label); } } } } }
    });
  }

  // Trade count
  var tradesCanvas = document.getElementById('trades-chart');
  if (tradesCanvas) { if (tradesCanvas._chart) tradesCanvas._chart.destroy();
    tradesCanvas._chart = new Chart(tradesCanvas.getContext('2d'), {
      type: 'bar',
      data: { labels: d, datasets: [
        { label: 'Neg\u00f3cios', data: slice(data.trade_counts), backgroundColor: volColors, borderWidth: 0, yAxisID: 'y' },
        { type: 'line', label: 'Pre\u00e7o', data: slice(data.closes), borderColor: '#0d9488', borderWidth: 1, pointRadius: 0, tension: 0.1, fill: false, yAxisID: 'y1' }
      ]},
      options: { responsive: true, maintainAspectRatio: false,
        scales: { x: { grid: { color: th.grid }, ticks: xTicks() },
          y: { position: 'left', grid: { color: th.grid }, ticks: { color: th.text }, title: { display: true, text: 'N\u00famero de Neg\u00f3cios' } },
          y1: { position: 'right', grid: { drawOnChartArea: false }, ticks: { color: th.text, callback: function(v) { return 'R$ ' + Number(v).toFixed(2).replace('.', ','); } } } },
        plugins: { legend: { display: true, position: 'top' }, tooltip: { callbacks: { title: function(i) { return fmtDate(i[0].label); } } } } }
    });
  }

  // Contracts
  var contractsCanvas = document.getElementById('contracts-chart');
  if (contractsCanvas) { if (contractsCanvas._chart) contractsCanvas._chart.destroy();
    contractsCanvas._chart = new Chart(contractsCanvas.getContext('2d'), {
      type: 'bar',
      data: { labels: d, datasets: [
        { label: 'Quantidade', data: slice(data.contracts), backgroundColor: volColors, borderWidth: 0, yAxisID: 'y' },
        { type: 'line', label: 'Pre\u00e7o', data: slice(data.closes), borderColor: '#0d9488', borderWidth: 1, pointRadius: 0, tension: 0.1, fill: false, yAxisID: 'y1' }
      ]},
      options: { responsive: true, maintainAspectRatio: false,
        scales: { x: { grid: { color: th.grid }, ticks: xTicks() },
          y: { position: 'left', grid: { color: th.grid }, ticks: { color: th.text, callback: function(v) { return fmtCompact(v); } }, title: { display: true, text: 'Quantidade' } },
          y1: { position: 'right', grid: { drawOnChartArea: false }, ticks: { color: th.text, callback: function(v) { return 'R$ ' + Number(v).toFixed(2).replace('.', ','); } } } },
        plugins: { legend: { display: true, position: 'top' }, tooltip: { callbacks: { title: function(i) { return fmtDate(i[0].label); } } } } }
    });
  }
}


// ── Fibonacci subtab ──
window.initFibonacciTab = function(ticker) {
  var tab = document.getElementById('tab-fibonacci'); if (!tab) return;
  fetch('/api/webui/company/' + encodeURIComponent(ticker) + '/fibonacci?_t=' + Date.now()).then(function(r) { return r.json(); }).then(function(data) {
    if (data._error) { tab.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>'; return; }
    renderFibonacciTab(tab, ticker, data);
  }).catch(function(err) { tab.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>'; });
};

function renderFibonacciTab(tab, ticker, data) {
  var swings = data.swings || [];
  var current = data.current_price;
  var html = '';

  // [v2.1.13] SHORT legend labels for the six evolution charts (the
  // user's ask: the legend does not need "Swing 4 semanas" — "4 sem."
  // says it); the TABLES keep the full names.
  var swingLabels = { 30: 'Swing 4 semanas', 90: 'Swing 12 semanas', 365: 'Swing 52 semanas' };
  var swingShort = { 30: '4 sem.', 90: '12 sem.', 365: '52 sem.' };
  var levelOptions = [0.236, 0.309, 0.382, 0.500, 0.618, 0.786, 1.000, 1.618, 2.618, 3.618, 4.236];

  // Global controls
  html += '<div class="fib-controls">';
  html += '<label>Entrada 1: <select id="fib-e1" onchange="recalcFib()">';
  levelOptions.forEach(function(l) { html += '<option value="' + l + '"' + (l === 0.382 ? ' selected' : '') + '>' + l.toFixed(3).replace('.', ',') + '</option>'; });
  html += '</select></label>';
  html += '<label>Entrada 2: <select id="fib-e2" onchange="recalcFib()">';
  levelOptions.forEach(function(l) { html += '<option value="' + l + '"' + (l === 0.618 ? ' selected' : '') + '>' + l.toFixed(3).replace('.', ',') + '</option>'; });
  html += '</select></label>';
  html += '<label>STOP: <select id="fib-stop" onchange="recalcFib()">';
  [0.05, 0.10, 0.15, 0.20, 0.25].forEach(function(l) { html += '<option value="' + l + '"' + (l === 0.10 ? ' selected' : '') + '>' + (l * 100).toFixed(0) + '%</option>'; });
  html += '</select></label>';
  html += '<label>Pre\u00e7o Atual: <strong>' + fmtBRL(current) + '</strong></label>';
  html += '</div>';

  tab._fibSwings = swings;
  tab._fibCurrent = current;
  tab._fibLabels = swingLabels;
  tab._fibShort = swingShort;
  tab._fibDivAdj = data.dividend_adjustments || [];
  // [v2.1.12] the EVOLUTION charts' series (the full OHLC history —
  // the six charts' rolling Mín/Máx + Entrada/Alvo/Stop lines recompute
  // from it on every recalc). A fresh fetch invalidates the rolling
  // memo (the cached windows belonged to the OLD series).
  tab._fibSeries = data.series || null;
  tab._fibRoll = null;

  html += '<div id="fib-content"></div>';
  tab.innerHTML = html;
  recalcFib();
}

function recalcFib() {
  var tab = document.getElementById('tab-fibonacci');
  if (!tab || !tab._fibSwings) return;
  var swings = tab._fibSwings;
  var current = tab._fibCurrent;
  var swingLabels = tab._fibLabels;

  var e1 = parseFloat(document.getElementById('fib-e1').value);
  var e2 = parseFloat(document.getElementById('fib-e2').value);
  var stopBuf = parseFloat(document.getElementById('fib-stop').value);

  var content = document.getElementById('fib-content');
  var html = '';

  swings.forEach(function(sw, idx) {
    var lb = sw.lookback_days;
    var label = swingLabels[lb] || ('Swing ' + lb);
    var high = sw.high_price;
    var low = sw.low_price;
    var range = high - low;

    var compraE1 = high - range * e1, compraE2 = high - range * e2;
    var compraS1 = high + range * e1, compraS2 = high + range * e2;
    var compraStop = high - range * e2 - range * stopBuf;
    var vendaE1 = low + range * e1, vendaE2 = low + range * e2;
    var vendaS1 = low - range * e1, vendaS2 = low - range * e2;
    var vendaStop = low + range * e2 + range * stopBuf;

    html += '<div class="fib-swing-section">';
    html += '<h3 class="fib-swing-title">' + label + '</h3>';
    html += '<div class="fib-swing-grid">';

    // Swing info table (Máxima, Mínima, Range, Datas, % vs current)
    html += '<div class="reg-table fib-section">';
    html += '<div class="reg-title">Swing</div>';
    html += '<table class="price-table">';
    html += '<tr><td>M\u00e1xima</td><td class="val">' + fmtBRL(high) + '</td><td class="pct">' + fmtDate(sw.high_date) + '</td></tr>';
    html += '<tr><td>M\u00ednima</td><td class="val">' + fmtBRL(low) + '</td><td class="pct">' + fmtDate(sw.low_date) + '</td></tr>';
    html += '<tr><td>Intervalo</td><td class="val">' + fmtBRL(range) + '</td><td class="pct">\u2014</td></tr>';
    html += '<tr><td>% da M\u00e1xima</td><td class="val">\u2014</td><td class="pct">' + fmtPctColored(current ? (current - high) / high : null) + '</td></tr>';
    html += '<tr><td>% da M\u00ednima</td><td class="val">\u2014</td><td class="pct">' + fmtPctColored(current ? (current - low) / low : null) + '</td></tr>';
    html += '</table>';
    html += '</div>';

    // COMPRA table
    html += '<div class="reg-table fib-setup compra">';
    html += '<div class="reg-title">COMPRA (High ' + fmtBRL(high) + ' \u2192 Low ' + fmtBRL(low) + ')</div>';
    html += '<table class="price-table">';
    html += '<tr><td>Entrada 1 (' + e1.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(compraE1) + '</td><td class="pct">' + fmtPctColored(current ? (compraE1 - current) / current : null) + '</td></tr>';
    html += '<tr><td>Entrada 2 (' + e2.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(compraE2) + '</td><td class="pct">' + fmtPctColored(current ? (compraE2 - current) / current : null) + '</td></tr>';
    html += '<tr><td>Sa\u00edda 1 (' + e1.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(compraS1) + '</td><td class="pct">' + fmtPctColored(current ? (compraS1 - current) / current : null) + '</td></tr>';
    html += '<tr><td>Sa\u00edda 2 (' + e2.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(compraS2) + '</td><td class="pct">' + fmtPctColored(current ? (compraS2 - current) / current : null) + '</td></tr>';
    html += '<tr><td>STOP (' + (stopBuf * 100).toFixed(0) + '%)</td><td class="val">' + fmtBRL(compraStop) + '</td><td class="pct">' + fmtPctColored(current ? (compraStop - current) / current : null) + '</td></tr>';
    html += '</table>';
    // [v2.1.12] THE EVOLUTION CHART under the COMPRA table (the user's
    // buy52/sell52 examples) — cotação + the period's OWN rolling
    // Mín/Máx + Entrada 1/2 + Alvo 1/2 + Stop (no min/max 12 mixing —
    // each set focuses on its own period).
    html += '<div class="fib-chart-title">Evolu\u00e7\u00e3o \u2014 COMPRA (' + label + ')</div>';
    html += '<div class="chart-container fib-evol-chart"><canvas id="fib-ch-' + lb + '-c"></canvas></div>';
    html += '</div>';

    // VENDA table
    html += '<div class="reg-table fib-setup venda">';
    html += '<div class="reg-title">VENDA (Low ' + fmtBRL(low) + ' \u2192 High ' + fmtBRL(high) + ')</div>';
    html += '<table class="price-table">';
    html += '<tr><td>Entrada 1 (' + e1.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(vendaE1) + '</td><td class="pct">' + fmtPctColored(current ? (vendaE1 - current) / current : null) + '</td></tr>';
    html += '<tr><td>Entrada 2 (' + e2.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(vendaE2) + '</td><td class="pct">' + fmtPctColored(current ? (vendaE2 - current) / current : null) + '</td></tr>';
    html += '<tr><td>Sa\u00edda 1 (' + e1.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(vendaS1) + '</td><td class="pct">' + fmtPctColored(current ? (vendaS1 - current) / current : null) + '</td></tr>';
    html += '<tr><td>Sa\u00edda 2 (' + e2.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(vendaS2) + '</td><td class="pct">' + fmtPctColored(current ? (vendaS2 - current) / current : null) + '</td></tr>';
    html += '<tr><td>STOP (' + (stopBuf * 100).toFixed(0) + '%)</td><td class="val">' + fmtBRL(vendaStop) + '</td><td class="pct">' + fmtPctColored(current ? (vendaStop - current) / current : null) + '</td></tr>';
    html += '</table>';
    // [v2.1.12] the VENDA twin under its table (six charts in total —
    // COMPRA + VENDA × 4/12/52 semanas).
    html += '<div class="fib-chart-title">Evolu\u00e7\u00e3o \u2014 VENDA (' + label + ')</div>';
    html += '<div class="chart-container fib-evol-chart"><canvas id="fib-ch-' + lb + '-v"></canvas></div>';
    html += '</div>';

    html += '</div>';
    html += '</div>';
  });

  // Dividend adjustments
  var divAdj = tab._fibDivAdj || [];
  if (divAdj && divAdj.length > 0) {
    html += '<div class="fib-swing-section">';
    html += '<h3 class="fib-swing-title">Ajustes de Dividendos</h3>';
    html += '<div class="reg-table fib-section" style="grid-column: 1 / -1;">';
    html += '<table class="price-table"><thead><tr><th>Data Ex</th><th>Valor</th><th>Data Pagamento</th></tr></thead><tbody>';
    divAdj.forEach(function(a) {
      html += '<tr><td>' + fmtDate(a.ex_date || a.payment_date || '') + '</td><td class="val">' + fmtBRL(a.rate) + '</td><td class="pct">' + fmtDate(a.payment_date || '') + '</td></tr>';
    });
    html += '</tbody></table>';
    html += '</div>';
    html += '</div>';
  }

  content.innerHTML = html;
  // [v2.1.12] mount the six evolution charts after the DOM lands.
  mountFibEvolutionCharts(tab, e1, e2, stopBuf);
}

// [v2.1.12] THE FIBONACCI EVOLUTION CHARTS (the user's buy52/sell52
// examples, from the Google Sheet): each period's chart reads cotação +
// the period's OWN rolling Mín/Máx (min/max of the trailing 4/12/52
// semanas ending at each date — the examples' min/max lines, WITHOUT
// the min12/max12 mixing: "each set of buy and sell should just focus
// on their time period") + Entrada 1/Entrada 2 + Alvo 1/Alvo 2 + Stop
// computed from those ROLLING extremes with the CURRENT selects (the
// same formulas the tables read — the lines step as the window rolls,
// exactly like the sheet's per-row formulas did).
function mountFibEvolutionCharts(tab, e1, e2, stopBuf) {
  var s = tab._fibSeries;
  if (!s || !s.dates || !s.dates.length) return;
  var th = chartTheme();
  var dates = s.dates, closes = s.closes, highs = s.highs, lows = s.lows;
  var n = dates.length;
  if (!tab._fibCharts) tab._fibCharts = {};
  var labels = tab._fibLabels || {};
  // [v2.1.13] the SHORT period names ride the evolution charts' legend
  // (the user's ask: "Mín (4 sem.)", not "Mín (Swing 4 semanas)").
  var shortLabels = tab._fibShort || {};

  // trailing-extreme helpers over the last P days ending at index i
  function rollExt(i, days) {
    var lim = i > 0 ? new Date(dates[i]) : null;
    var mn = Infinity, mx = -Infinity, j = i;
    while (j >= 0) {
      if (lim && (new Date(dates[j])).getTime() < lim.getTime() - days * 86400000) break;
      if (lows[j] < mn) mn = lows[j];
      if (highs[j] > mx) mx = highs[j];
      j--;
    }
    return { mn: mn, mx: mx };
  }

  // the rolling window series for period lb (one pass, memoized per lb)
  function rollingFor(lb) {
    if (!tab._fibRoll) tab._fibRoll = {};
    if (tab._fibRoll[lb + '']) return tab._fibRoll[lb + ''];
    // the chart window = the last lb calendar days (the tables' own
    // window); each point's extremes look BACK lb days (full history).
    var last = new Date(dates[n - 1]);
    var start = last.getTime() - lb * 86400000;
    var w = { labels: [], closes: [], mn: [], mx: [] };
    for (var i = 0; i < n; i++) {
      if ((new Date(dates[i])).getTime() < start) continue;
      var r = rollExt(i, lb);
      if (!isFinite(r.mn) || !isFinite(r.mx)) continue;
      w.labels.push(dates[i]);
      w.closes.push(closes[i]);
      w.mn.push(r.mn);
      w.mx.push(r.mx);
    }
    tab._fibRoll[lb + ''] = w;
    return w;
  }

  var dot = [2, 3], dash = [7, 4];

  function lineDs(label, data, color, style, width, order) {
    return { type: 'line', label: label, data: data,
             borderColor: color, backgroundColor: color,
             borderWidth: width || 1.5, borderDash: style || [],
             pointRadius: 0, tension: 0, spanGaps: true,
             fill: false, order: order == null ? 1 : order };
  }

  (tab._fibSwings || []).forEach(function(sw) {
    var lb = sw.lookback_days;
    ['c', 'v'].forEach(function(side) {
      var cv = document.getElementById('fib-ch-' + lb + '-' + side);
      if (!cv) return;
      var w = rollingFor(lb);
      if (w.labels.length < 2) return;
      var range = [], e1a = [], e2a = [], a1 = [], a2 = [], stp = [];
      for (var i = 0; i < w.labels.length; i++) {
        var rg = w.mx[i] - w.mn[i];
        range.push(rg);
        if (side === 'c') {
          // COMPRA: entra na queda (máx − retração), alvo acima do máx
          e1a.push(w.mx[i] - rg * e1);
          e2a.push(w.mx[i] - rg * e2);
          a1.push(w.mx[i] + rg * e1);
          a2.push(w.mx[i] + rg * e2);
          stp.push(w.mx[i] - rg * e2 - rg * stopBuf);
        } else {
          // VENDA: entra na alta (mín + retração), alvo abaixo do mín
          e1a.push(w.mn[i] + rg * e1);
          e2a.push(w.mn[i] + rg * e2);
          a1.push(w.mn[i] - rg * e1);
          a2.push(w.mn[i] - rg * e2);
          stp.push(w.mn[i] + rg * e2 + rg * stopBuf);
        }
      }
      var period = shortLabels[lb] || labels[lb] || ('Swing ' + lb);
      var cfg = {
        type: 'line',
        data: { labels: w.labels, datasets: [
          lineDs('Cota\u00e7\u00e3o', w.closes, '#334155', [], 2.5, 0),
          lineDs('M\u00edn (' + period + ')', w.mn, '#dc2626', dash),
          lineDs('M\u00e1x (' + period + ')', w.mx, '#16a34a', dash),
          lineDs('Entrada 1', e1a, '#f5c211', dot),
          lineDs('Entrada 2', e2a, '#f5c211', dash),
          lineDs('Alvo 1', a1, '#3b82f6', dot),
          lineDs('Alvo 2', a2, '#3b82f6', dash),
          lineDs('Stop', stp, '#a855f7', dot),
        ]},
        options: {
          responsive: true, maintainAspectRatio: false,
          interaction: { mode: 'index', intersect: false },
          scales: {
            x: { grid: { color: th.grid }, ticks: { color: th.text,
                 maxTicksLimit: 8, callback: function(v) {
                   return fmtDate(this.getLabelForValue(v)); } } },
            y: { grid: { color: th.grid }, ticks: { color: th.text,
                 callback: function(v) { return 'R$ ' + Number(v).toFixed(2).replace('.', ','); } },
                 title: { display: true, text: 'R$' } },
          },
          plugins: {
            legend: { display: true, position: 'top',
                      labels: { color: th.text, boxWidth: 14 } },
            tooltip: { callbacks: {
              title: function(items) { return fmtDate(items[0].label); },
              label: function(ctx) {
                return ctx.dataset.label + ': R$ ' +
                  Number(ctx.parsed.y).toFixed(2).replace('.', ',');
              },
            }},
          },
        },
      };
      var key = lb + '-' + side;
      if (tab._fibCharts[key]) { try { tab._fibCharts[key].destroy(); } catch (err) {} }
      tab._fibCharts[key] = new Chart(cv.getContext('2d'), cfg);
    });
  });
}

window.recalcFib = recalcFib;

// ── Financials subtab: Visão Geral ──
window.initFinVisaoGeral = function(ticker) {
  var tab = document.getElementById('tab-fin-visao-geral'); if (!tab) return;
  // [v2.1.7] THE SECTOR-MEDIAN fetch rides in PARALLEL (the Margens
  // benchmark column — the review's ~80% pick): the medians read the
  // payload-cached screener walk (first build is the sector's own,
  // every later one is ⚡), and a failure simply renders no column.
  Promise.all([
    fetch('/api/webui/company/' + encodeURIComponent(ticker) + '/financials-overview?_t=' + Date.now())
      .then(function(r) { return r.json(); }),
    fetch('/api/webui/tools/comparison/medians?ticker=' + encodeURIComponent(ticker))
      .then(function(r) { return r.json(); })
      .catch(function() { return null; })
  ])
    .then(function(res) {
      var data = res[0];
      var medians = (res[1] && res[1].status === 'ok') ? res[1] : null;
      if (data._error) { tab.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>'; return; }
      renderFinVisaoGeral(tab, ticker, data, medians);
    })
    .catch(function(err) { tab.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>'; });
};

function renderFinVisaoGeral(tab, ticker, data, sectorMedians) {
  var ttm = data.ttm || null;
  var annual = data.annual || {};
  var quarterly = data.quarterly || {};
  var ratios = data.ratios || {};
  var annualPeriods = annual.periods || [];
  var quarterlyPeriods = quarterly.periods || [];
  var html = '';

  // [v1.26.1] Provenance line — the overview payload is cached in the
  // webui_payloads table keyed by the company's DFP+ITR×COTAHIST
  // fingerprint; when this load came from the cache the note says when
  // it was computed (it refreshes automatically when new demonstrações
  // or cotações sync — the fingerprint changes, the cache misses).
  if (data.cache_note) {
    html += '<div class="fin-cache-note"><span class="fin-cache-bolt">⚡</span> ' + esc(data.cache_note) + '</div>';
  }

  // ── Section 1: Resultado TTM (real trailing twelve months) + Margens ──
  // [v1.3 fix 1] Uses the ttm mode (compute_ttm_with_engines) — the TTM window
  // ending at the latest quarter. Falls back to the latest annual statement
  // only when TTM can't be computed (< 4 quarters of history).
  var isTTM = !!(ttm && ttm.metrics);
  var m = isTTM ? ttm.metrics : ((annualPeriods[0] || {}).metrics || {});
  var r = isTTM ? (ttm.ratios || {}) : ((annualPeriods[0] || {}).ratios || {});
  var prevM = isTTM ? (ttm.year_ago_metrics || {}) : {};
  var title;
  if (isTTM) {
    title = 'Resultado TTM — ' + (ttm.quarter || '') +
            (ttm.period_range ? ' (' + ttm.period_range + ')' : '');
  } else {
    title = 'Resultado Anual — ' + ((annualPeriods[0] || {}).period || '—');
  }
  html += '<div class="preco-grid">';
  html += '<div class="reg-table"><div class="reg-title">' + title + '</div><table class="price-table">';
  html += finRowDelta('Receita Líquida', m.receita_liquida, prevM.receita_liquida);
  html += finRowDelta('Lucro Bruto', m.lucro_bruto, prevM.lucro_bruto);
  html += finRowDelta('EBIT', m.ebit, prevM.ebit);
  // [v2.1.3 · openai 7] the EBITDA row NAMES its method when D&A is
  // unavailable: the payload's ebitda_method "ebit_only" means the
  // number is really EBIT wearing the EBITDA label (a silently
  // relabeled proxy taught the user to trust a number that wasn't
  // one) — the row says what it is.
  html += finRowDelta(
    m.ebitda_method === 'ebit_only'
      ? 'EBITDA (≈ EBIT — D&A indisponível)'
      : 'EBITDA',
    m.ebitda, prevM.ebitda);
  html += finRowDelta('Lucro Líquido', m.lucro_liquido, prevM.lucro_liquido);
  html += '</table></div>';
  // [v1.7.1 fix1] Margens: single-column rows — the trailing Δ column was
  // always "—" (margins are ratios, Δ vs year-ago isn't shown), so it's gone
  // (finRowPct1, same as the WACC/DuPont/Altman boxes).
  // [v2.1.7] THE BENCHMARK COLUMN (the v2.1.2 review's ~80% pick): when
  // the sector medians resolved, every Margens row that has a twin metric
  // carries "vs o setor" — the company's number beside the MEDIAN of its
  // whole sector (the same medians the Comparação grid's Mediana do Setor
  // column reads), the delta painted green/red. The column only exists
  // when the median exists (a metric the sector doesn't carry reads "—").
  var _med = (sectorMedians && sectorMedians.medians) || {};
  var _hasBench = !!(_med['ROE'] || _med['Marg. Líquida'] || _med['Marg. Bruta']
                     || _med['Marg. EBITDA'] || _med['ROA']);
  function finRowPctBench(label, value, chip, medLabel) {
    var base = finRowPct1(label, value, chip);
    if (!_hasBench) return base;
    var m = _med[medLabel];
    var cell;
    if (m && m.fmt) {
      var delta = null;
      if (m.raw !== null && m.raw !== undefined && value !== null
          && value !== undefined) delta = value - m.raw;
      cell = '<span class="fin-bench-med" title="Mediana do setor de ' +
        valEsc(sectorMedians.sector || '') + ' — ' + valEsc(String(medLabel)) +
        '">' + valEsc(m.fmt) + '</span>' +
        (delta === null ? '' : ' <span style="font-size:10px;color:' +
          (delta >= 0 ? 'var(--color-success)' : 'var(--color-danger)') +
          '">' + (delta >= 0 ? '+' : '−') +
          Math.abs(delta * 100).toFixed(1).replace('.', ',') + ' p.p.</span>');
    } else {
      cell = '<span class="muted">—</span>';
    }
    // the bench cell goes INTO the row's second cell (the price-table rows
    // are 2-col; the medians stack under the value — the mobile-safe read)
    return base.replace('</td></tr>', ' · ' + cell + '</td></tr>');
  }
  html += '<div class="reg-table"><div class="reg-title">Margens ' + (isTTM ? '(TTM)' : '') + '</div><table class="price-table">';
  // [WebUI 2.0.1] The ROE/ROA/ROIC rows wear the profitability ladder —
  // the SAME scheme the Retornos grid + the Resultado TTM table wear
  // (the user's ask: "ROE and ROA didnt get the color scheme, also add
  // ROIC here"). ROE/ROA read the TTM ratios; ROIC rides the payload
  // (data.roic — the registry's own TTM ROIC, shipped by
  // financials.overview) — the chips come with them (margin_chips).
  // [WebUI 2.0.2] The four MARGIN rows join them — the user's NEW margins
  // sheet (upload/Margem-bruta-liquida-ebit-ebitda.png →
  // skills/_colors/margins.py: ≤0 salmão Prejuízo / 0–10% creme Fina /
  // 10–20% verde Saudável / >20% azul Forte — the same {bg, color, range}
  // chip shape; plain value when the chip is absent).
  var mchips = data.margin_chips || {};
  html += finRowPctBench('Margem Bruta', r.marg_bruta, mchips.marg_bruta, 'Marg. Bruta');
  html += finRowPctBench('Margem EBITDA', r.marg_ebitda, mchips.marg_ebitda, 'Marg. EBITDA');
  html += finRowPctBench('Margem Operacional (EBIT)', r.marg_ebit, mchips.marg_ebit, 'Marg. EBIT');
  html += finRowPctBench('Margem Líquida', r.marg_liquida, mchips.marg_liquida, 'Marg. Líquida');
  html += finRowPctBench('ROE', r.roe, mchips.roe, 'ROE');
  html += finRowPctBench('ROA', r.roa, mchips.roa, 'ROA');
  html += finRowPct1('ROIC', data.roic, mchips.roic);
  html += '</table></div>';
  // [v1.7.1 fix1] Balanço: Δ column now real — latest TTM (4-quarter average
  // snapshot) vs TTM one year ago, same semantics as the Resultado table.
  html += '<div class="reg-table"><div class="reg-title">Balanço Patrimonial</div><table class="price-table">';
  html += finRowDelta('Ativo Total', m.ativo_total, prevM.ativo_total);
  html += finRowDelta('Caixa e Equivalentes', m.caixa, prevM.caixa);
  html += finRowDelta('Dívida Bruta', m.divida_bruta, prevM.divida_bruta);
  html += finRowDelta('Dívida Líquida', numSub(m.divida_bruta, m.caixa), numSub(prevM.divida_bruta, prevM.caixa));
  html += finRowDelta('Patrimônio Líquido', m.patrimonio_liquido, prevM.patrimonio_liquido);
  html += '</table></div>';
  // [v1.7.1 fix1] Fluxo de Caixa: same Δ 1A treatment as Resultado/Balanço
  // (was a hardcoded "—" placeholder column).
  html += '<div class="reg-table"><div class="reg-title">Fluxo de Caixa ' + (isTTM ? '(TTM)' : '') + '</div><table class="price-table">';
  html += finRowDelta('FCO (Operacional)', m.fco, prevM.fco);
  html += finRowDelta('FCI (Investimento)', m.fci, prevM.fci);
  html += finRowDelta('FCF (FCO+FCI)', numAdd(m.fco, m.fci), numAdd(prevM.fco, prevM.fci));
  html += '</table></div>';
  html += '</div>';

  // ── Section 1.5: Conversão da Receita em Lucro (DRE waterfall) ──
  // [v1.7.1] Client-derived from the payloads already loaded (annual =
  // newest DFP year, quarterly = newest standalone quarter) — the
  // Anual/Trimestral pills re-derive instantly, no refetch. Deltas are
  // computed from the DRE subtotals (Custos = Receita − Lucro Bruto, …),
  // so no reliance on per-line code presence or sign conventions.
  // [v1.7.1 fix2] These pills now drive the SAME shared state as the
  // Trajetória chart and the Tendência table (tab._finPeriod) — clicking
  // Anual/Trimestral here switches all THREE cards together.
  var hasWf = (annualPeriods.length > 0) || (quarterlyPeriods.length > 0);
  if (hasWf) {
    html += '<div class="chart-section fin-wf-card">';
    html += '<div class="chart-header"><div class="reg-title">Conversão da Receita em Lucro' +
            ' <span id="fin-wf-period" class="fin-wf-period"></span>' +
            ' <span class="val-info" title="Cada barra de dedução é derivada da diferença entre os subtotais da DRE (ex.: Custos = Receita − Lucro Bruto). Impostos e Outros = residual (IR/CSLL, participações, equivalência e itens não recorrentes).">ⓘ</span></div>';
    html += '<div class="prov-pills fin-wf-pills">';
    html += '<button type="button" class="prov-pill" data-wf-mode="anual">Anual</button>';
    html += '<button type="button" class="prov-pill" data-wf-mode="trimestral">Trimestral</button>';
    html += '</div></div>';
    html += '<div class="chart-container"><canvas id="fin-waterfall-chart" aria-label="Cascata da DRE: da receita líquida ao lucro líquido"></canvas></div>';
    html += '<div class="muted fin-wf-note">Anual = último exercício anual (DFP) · Trimestral = último trimestre isolado. Barras vermelhas reduzem o resultado, verdes somam.</div>';
    html += '</div>';
  }

  // ── Section 2: Trajetória chart — Anual | Trimestral ──
  // [v1.7.1 fix1] The card now renders when EITHER dataset exists and gets
  // the same Anual/Trimestral toggle as the Tendência table below. The toggle
  // is client-side only (annual + quarterly payloads are already on the page).
  // [v1.7.1 fix2] The pills share ONE state (tab._finPeriod) with the DRE
  // waterfall above — ALL THREE cards always show the same period type.
  var hasTraj = (annualPeriods.length > 0) || (quarterlyPeriods.length > 0);
  if (hasTraj) {
    html += '<div class="chart-section fin-traj-card">';
    html += '<div class="chart-header"><div class="reg-title" id="fin-traj-title">Trajetória</div>' + finPeriodPillsHtml() + '</div>';
    html += '<div class="chart-container"><canvas id="fin-trend-chart" aria-label="Trajetória: receita, EBITDA e lucro por período"></canvas></div></div>';
  }

  // ── [v2.1.7] Section 2b: Indicadores na Trajetória (the v2.1.2 review's
  // ratio trend chart, ~100% reuse): ROE · D/E (Dívida Bruta/PL) · Giro do
  // Ativo (Receita/Ativo) per EXERCISE — computed client-side from the same
  // annual periods the Trajetória chart renders, one line each, the ROE
  // answer "is ROE improving?" over the years the table can't show.
  var annForRatios = (annualPeriods || []).slice().reverse();
  var hasRatioTrend = annForRatios.length >= 2 && annForRatios.some(function(p) {
    var mm = p.metrics || {};
    return mm.lucro_liquido != null && mm.patrimonio_liquido;
  });
  if (hasRatioTrend) {
    html += '<div class="chart-section fin-traj-card">';
    html += '<div class="chart-header"><div class="reg-title">Indicadores na Trajetória (anual)</div></div>';
    html += '<div class="chart-container"><canvas id="fin-ratios-chart" aria-label="ROE, Dívida/PL e Giro do Ativo por exercício"></canvas></div>' +
      '<div class="muted fin-wf-note">ROE = lucro ÷ PL · D/E = dívida bruta ÷ PL · Giro = receita ÷ ativo — um por exercício anual (DFP).</div></div>';
  }

  // ── [v2.1.7] Section 2c: Qualidade dos Lucros — FCO × Lucro (the v2.1.1
  // review's still-open pick, ~85% reuse): the FCO bars against the Lucro
  // Líquido line per exercise — where they diverge, accruals build (lucro
  // sem caixa); where FCO leads, the cash conversion is real.
  var hasFcoLucro = annForRatios.length >= 2 && annForRatios.some(function(p) {
    return (p.metrics || {}).fco != null;
  });
  if (hasFcoLucro) {
    html += '<div class="chart-section fin-traj-card">';
    html += '<div class="chart-header"><div class="reg-title">Qualidade dos Lucros — FCO × Lucro (anual)</div></div>';
    html += '<div class="chart-container"><canvas id="fin-fco-lucro-chart" aria-label="Fluxo de caixa operacional contra lucro líquido por exercício"></canvas></div>' +
      '<div class="muted fin-wf-note">FCO acima do lucro = caixa convertendo melhor que o resultado contábil; FCO abaixo por mais de um exercício = acumulação de accruals.</div></div>';
  }

  // ── [v2.1.7] Section 2d: Alocação de Capital (the review's FCO−FCI=FCL
  // card, 100% reuse) + the DVA payout per exercise (the v2.1.1 pick):
  // per year — FCO | FCI | FCL (FCO+FCI) | Proventos pagos × o lucro do
  // exercício — where the cash went, exercise by exercise.
  var hasAlloc = annForRatios.length > 0 && annForRatios.some(function(p) {
    var mm = p.metrics || {};
    return mm.fco != null || mm.fci != null;
  });
  var dvaRows = (data.dva_payout && data.dva_payout.rows) || [];
  if (hasAlloc || dvaRows.length) {
    html += '<div class="reg-table fin-alloc-card">';
    html += '<div class="fin-trend-head"><div class="reg-title">Alocação de Capital (anual)' +
      (dvaRows.length ? ' + Distribuição por Exercício' : '') + '</div></div>';
    html += '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
      '<th>Exercício</th><th class="th-num">FCO</th><th class="th-num">FCI</th>' +
      '<th class="th-num">FCL (FCO+FCI)</th>' +
      (dvaRows.length ? '<th class="th-num">JCP</th><th class="th-num">Dividendos</th><th class="th-num">Retidos</th><th class="th-num">Payout</th>' : '') +
      '</tr></thead><tbody>';
    annForRatios.forEach(function(p) {
      var mm = p.metrics || {};
      var fcl = numAdd(mm.fco, mm.fci);
      html += '<tr><td class="cart-name">' + esc(String(p.period || '')) + '</td>' +
        '<td class="val-val">' + fmtCompact(mm.fco) + '</td>' +
        '<td class="val-val">' + fmtCompact(mm.fci) + '</td>' +
        '<td class="val-val"' + (fcl !== null && fcl < 0 ? ' style="color:var(--color-danger)"' : '') + '>' +
        fmtCompact(fcl) + '</td>';
      var dv = null;
      for (var i = 0; i < dvaRows.length; i++) {
        if (String(dvaRows[i].year) === String(p.year || (p.period || ''))) { dv = dvaRows[i]; break; }
      }
      if (dvaRows.length) {
        html += '<td class="val-val">' + (dv && dv.jcp != null ? valNumHtml(fmtCompact(dv.jcp)) : '<span class="muted">—</span>') + '</td>' +
          '<td class="val-val">' + (dv && dv.dividendos != null ? valNumHtml(fmtCompact(dv.dividendos)) : '<span class="muted">—</span>') + '</td>' +
          '<td class="val-val">' + (dv && dv.retidos != null ? valNumHtml(fmtCompact(dv.retidos)) : '<span class="muted">—</span>') + '</td>' +
          '<td class="val-val">' + (dv && dv.payout != null ? valNumHtml((dv.payout * 100).toFixed(1).replace('.', ',') + '%') : '<span class="muted">—</span>') + '</td>';
      }
      html += '</tr>';
    });
    // DVA years the annual table doesn't carry (older/other basis).
    dvaRows.forEach(function(dv) {
      var known = annForRatios.some(function(p) {
        return String(p.year || (p.period || '')) === String(dv.year);
      });
      if (known) return;
      html += '<tr><td class="cart-name">' + esc(String(dv.year)) + '</td>' +
        '<td class="val-val"><span class="muted">—</span></td>' +
        '<td class="val-val"><span class="muted">—</span></td>' +
        '<td class="val-val"><span class="muted">—</span></td>' +
        '<td class="val-val">' + (dv.jcp != null ? valNumHtml(fmtCompact(dv.jcp)) : '<span class="muted">—</span>') + '</td>' +
        '<td class="val-val">' + (dv.dividendos != null ? valNumHtml(fmtCompact(dv.dividendos)) : '<span class="muted">—</span>') + '</td>' +
        '<td class="val-val">' + (dv.retidos != null ? valNumHtml(fmtCompact(dv.retidos)) : '<span class="muted">—</span>') + '</td>' +
        '<td class="val-val">' + (dv.payout != null ? valNumHtml((dv.payout * 100).toFixed(1).replace('.', ',') + '%') : '<span class="muted">—</span>') + '</td></tr>';
    });
    html += '</tbody></table></div>';
    html += '<div class="muted fin-wf-note">FCL = FCO + FCI (o caixa livre depois de investir) — o que sobrou paga dividendo, abate dívida ou vira caixa. JCP/Dividendos/Retidos vêm do DVA de cada exercício; Payout = (JCP + Dividendos) ÷ lucro líquido do exercício.</div>';
    html += '</div>';
  }

  // ── Section 3: Tendência table — Anual | Trimestral ──
  // [v1.7.1 fix1] Was "Quarterly Trend" (quarterly-only, English title).
  // Now PT-BR and driven by the same shared toggle: Anual = 10 DFP years with
  // YoY deltas, Trimestral = 8 standalone quarters with QoQ deltas (as before).
  // [v1.7.1 fix2] Also follows the waterfall pills (shared tab._finPeriod).
  if (hasTraj) {
    html += '<div class="reg-table fin-trend-card">';
    html += '<div class="fin-trend-head"><div class="reg-title" id="fin-trend-title">Tendência</div>' + finPeriodPillsHtml() + '</div>';
    html += '<div id="fin-trend-table-wrap"></div>';
    html += '</div>';
  }

  // ── Section 4: Análise de Risco — WACC (what-if) + DuPont + Altman Z ──
  // [WebUI v1.3 fix 2] Single-column tables — the old trailing Δ column was
  // always "—" in these boxes, so it is gone (finRow1/finRowPct1 helpers).
  // [v2.1.7] THE WACC WHAT-IF (the v2.1.2 review's ~60% pick): the card
  // grew an interactive calculator — the official WACC rides the head, the
  // inputs (Ke · Kd · IR · % dívida) re-compute WACC LIVE client-side from
  // the weighted average, and the verdict line reads it against the ROIC
  // (valor criado quando ROIC > WACC). The inputs pre-fill from the
  // registry's own components when the payload carries them.
  var wc = data.wacc_components || null;
  var waccOfficial = ratios.wacc;
  var roicVal = data.roic;
  html += '<div class="reg-table fin-wacc-card">';
  html += '<div class="reg-title">WACC' +
    (waccOfficial !== null && waccOfficial !== undefined
       ? ' — oficial ' + (waccOfficial * 100).toFixed(2).replace('.', ',') + '%' : '') +
    ' <span class="val-info" title="WACC = Ke × E/(D+E) + Kd × (1−IR) × D/(D+E) — o custo do capital que o ROIC precisa superar para criar valor. Mexa nos inputs e o WACC recalcula na hora.">ⓘ</span></div>';
  html += '<div class="fin-wacc-inputs">' +
    '<label>Ke %<input type="number" id="wacc-ke" step="0.1" min="0" max="100" value="' +
      ((wc && wc.coe != null ? wc.coe * 100 : 15).toFixed(1)) + '"></label>' +
    '<label>Kd %<input type="number" id="wacc-kd" step="0.1" min="0" max="100" value="' +
      ((wc && wc.kd != null ? wc.kd * 100 : 10).toFixed(1)) + '"></label>' +
    '<label>IR %<input type="number" id="wacc-tax" step="0.5" min="0" max="100" value="' +
      ((wc && wc.tax != null ? wc.tax * 100 : 34.0).toFixed(1)) + '"></label>' +
    '<label>% Dívida<input type="number" id="wacc-dw" step="1" min="0" max="100" value="' +
      ((wc && wc.d_weight != null ? wc.d_weight * 100 : 0).toFixed(0)) + '"></label>' +
    '</div>';
  html += '<table class="price-table" style="margin-top:8px;">' +
    '<tr><td>WACC (what-if)</td><td class="val" id="wacc-whatif-val" style="font-weight:700;">—</td></tr>' +
    (roicVal !== null && roicVal !== undefined
       ? '<tr><td>ROIC vs WACC</td><td class="val" id="wacc-roic-verdict">—</td></tr>' : '') +
    '</table>';
  html += '<div class="muted fin-wf-note">O what-if recalcula na hora (sem salvar) — compara com o oficial no título; o ROIC precisa superar o WACC para criar valor.</div>';
  html += '</div>';
  html += '<div class="reg-table"><div class="reg-title">DuPont ROE</div><table class="price-table">';
  // [WebUI v2.0.2] The DuPont Margem Líquida wears the margins ladder too
  // ("financeiro and other margins" — margin_chips.dupont_marg_liquida).
  html += finRowPct1('Margem Líquida', ratios.net_margin !== undefined ? ratios.net_margin : ratios.margem_liquida, (data.margin_chips || {}).dupont_marg_liquida);
  html += finRow1('Giro do Ativo', ratios.asset_turnover, 'num');
  html += finRow1('Alavancagem', ratios.financial_leverage, 'num');
  html += finRowPct1('ROE (DuPont)', ratios.dupont);
  html += '</table></div>';
  html += '<div class="reg-table"><div class="reg-title">Altman Z-Score</div><table class="price-table">';
  html += finRow1('Z-Score', ratios.altman_z, 'num');
  var zVal = ratios.altman_z;
  var zVerdict = zVal === null || zVal === undefined ? '—' : (zVal > 2.99 ? 'Segura' : zVal > 1.81 ? 'Zona Cinzenta' : 'Distress');
  html += '<tr><td>Veredito</td><td class="val">' + zVerdict + '</td></tr>';
  html += '</table></div>';
  html += '</div>';

  // ── Section 5: Red Flags — the compact POINTER [v2.0.14] ──
  // The user's ask: the Red Flags Contábeis table "lets split into new
  // sub tab". The full table (with untruncated detail + per-check
  // explanations) now lives on the financeiro → Red Flags subtab; the
  // Visão Geral keeps the one-line verdict + the link. rf.error = the
  // check itself failed (distinct from "no rows").
  var rf = data.red_flags;
  html += '<div class="reg-table"><div class="reg-title">Red Flags Contábeis' +
          (rf && rf.error ? '' : (rf && rf.has_warnings ? ' — \u26a0 atenção' : (rf ? ' — OK' : ''))) + '</div>';
  if (rf && rf.error) {
    html += '<div class="error" style="margin:0;">' + esc(rf.error) + '</div>';
  } else if (rf && rf.rows && rf.rows.length > 0) {
    var rfWarn = 0;
    (rf.rows || []).forEach(function(row) {
      if (String(row[1] || '').indexOf('\u26a0') >= 0) rfWarn++;
    });
    html += '<div style="display:flex;align-items:center;gap:var(--space-3);' +
            'flex-wrap:wrap;">' +
      '<span class="' + (rfWarn ? 'val-neg' : 'val-pos') + '" style="font-weight:600;">' +
      (rfWarn ? '\u26a0 ' + rfWarn + ' verifica\u00e7\u00e3o(\u00f5es) com aten\u00e7\u00e3o' :
               '\u2713 ' + rf.rows.length + ' verifica\u00e7\u00f5es OK') +
      '</span>' +
      '<span class="muted" style="font-size:11px;">' + rf.rows.length +
      ' identidades cont\u00e1beis checadas (toler\u00e2ncia 5%)</span>' +
      // [v2.0.16] mistral F-B1 (carried from Round F) — data-nav-sub
      // rides the link: the deep-nav interceptor only catches
      // a.subtab-btn[data-nav-sub], so this link did a FULL page
      // reload on every click (the one remaining v2.0.14 regression-
      // class interaction break — one attribute).
      '<a class="subtab-btn" data-nav-sub="red_flags" href="/webui/company/' + encodeURIComponent(tab.getAttribute('data-ticker') || '') +
      '/financeiro/red-flags" style="margin-left:auto;">' +
      '\u26a0 Ver Red Flags completas \u2192</a></div>';
  } else {
    html += '<div class="loading">Nenhum dado contábil disponível para validação.</div>';
  }
  html += '</div>';

  tab.innerHTML = html;

  // [v1.7.1 fix2] ONE shared Anual/Trimestral state (tab._finPeriod) now
  // drives ALL THREE period cards: the DRE waterfall, the Trajetória chart
  // and the Tendência table. v1.7.1/fix1 kept the waterfall on a separate
  // tab._wf state, so its pills didn't move the other two cards (user
  // report: toggling "Conversão da Receita em Lucro" left Trajetória/
  // Tendência behind). Default = Anual when DFP years exist, Trimestral
  // otherwise; every pill group stays in sync via syncFinPeriodPills.
  tab._finPeriod = {
    annual: annualPeriods, quarterly: quarterlyPeriods,
    yearEndPrices: data.year_end_prices || {},
    mode: annualPeriods.length > 0 ? 'anual' : 'trimestral'
  };
  syncFinPeriodPills(tab);
  if (hasWf) renderFinWaterfall(tab);
  if (hasTraj) {
    renderFinTrajChart(tab);
    renderFinTrendTable(tab);
  }
  // [v2.1.7] the two new chart cards + the WACC calculator.
  if (hasRatioTrend) renderFinRatiosChart(tab);
  if (hasFcoLucro) renderFinFcoLucroChart(tab);
  initFinWaccWhatIf(tab, waccOfficial, roicVal);
}

// ── [v2.1.7] Indicadores na Trajetória — ROE · D/E · Giro per year ──────
function renderFinRatiosChart(tab) {
  var canvas = document.getElementById('fin-ratios-chart');
  if (!canvas) return;
  var periods = ((tab._finPeriod && tab._finPeriod.annual) || [])
    .slice().reverse();   // oldest-first
  if (!periods.length) return;
  var labels = periods.map(function(p) { return p.period || ''; });
  function series(fn) {
    return periods.map(function(p) {
      var v = fn(p.metrics || {});
      return (v === null || v === undefined || !isFinite(v)) ? null : v * 100;
    });
  }
  var roe = series(function(mm) {
    return (mm.lucro_liquido != null && mm.patrimonio_liquido)
      ? mm.lucro_liquido / mm.patrimonio_liquido : null; });
  var de = series(function(mm) {
    return (mm.divida_bruta != null && mm.patrimonio_liquido)
      ? mm.divida_bruta / mm.patrimonio_liquido : null; });
  var giro = series(function(mm) {
    return (mm.receita_liquida != null && mm.ativo_total)
      ? mm.receita_liquida / mm.ativo_total : null; });
  var th = chartTheme();
  if (canvas._chart) canvas._chart.destroy();
  canvas._chart = new Chart(canvas.getContext('2d'), {
    type: 'line',
    data: { labels: labels, datasets: [
      { label: 'ROE (%)', data: roe, borderColor: '#0d9488', backgroundColor: '#0d9488',
        borderWidth: 2, pointRadius: 3, tension: 0.25, fill: false, spanGaps: true },
      { label: 'D/E — dívida ÷ PL (%)', data: de, borderColor: '#dc2626', backgroundColor: '#dc2626',
        borderWidth: 2, pointRadius: 3, tension: 0.25, fill: false, spanGaps: true },
      { label: 'Giro do ativo (%)', data: giro, borderColor: '#f59e0b', backgroundColor: '#f59e0b',
        borderWidth: 2, pointRadius: 3, tension: 0.25, fill: false, spanGaps: true },
    ] },
    options: { responsive: true, maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      scales: { x: { grid: { color: th.grid }, ticks: { color: th.text } },
                y: { grid: { color: th.grid }, ticks: { color: th.text,
                  callback: function(v) { return Number(v).toFixed(0) + '%'; } } } },
      plugins: { legend: { display: true, position: 'top' },
        tooltip: { callbacks: { label: function(ctx) {
          return ctx.dataset.label.split(' (')[0] + ': ' +
            Number(ctx.parsed.y).toFixed(1).replace('.', ',') + '%';
        } } } }
    }
  });
}

// ── [v2.1.7] Qualidade dos Lucros — FCO (bars) × Lucro Líquido (line) ───
function renderFinFcoLucroChart(tab) {
  var canvas = document.getElementById('fin-fco-lucro-chart');
  if (!canvas) return;
  var periods = ((tab._finPeriod && tab._finPeriod.annual) || [])
    .slice().reverse();
  if (!periods.length) return;
  var labels = periods.map(function(p) { return p.period || ''; });
  var fco = periods.map(function(p) {
    var v = (p.metrics || {}).fco;
    return v == null ? null : v / 1e6; });
  var lucro = periods.map(function(p) {
    var v = (p.metrics || {}).lucro_liquido;
    return v == null ? null : v / 1e6; });
  var th = chartTheme();
  if (canvas._chart) canvas._chart.destroy();
  canvas._chart = new Chart(canvas.getContext('2d'), {
    type: 'bar',
    data: { labels: labels, datasets: [
      { label: 'FCO (R$ mi)', data: fco, backgroundColor: '#0d9488',
        borderWidth: 0, order: 2 },
      { label: 'Lucro Líquido (R$ mi)', data: lucro, type: 'line',
        borderColor: '#a855f7', backgroundColor: '#a855f7',
        borderWidth: 2, pointRadius: 3, tension: 0.25, fill: false,
        spanGaps: true, order: 1 },
    ] },
    options: { responsive: true, maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      scales: { x: { grid: { color: th.grid }, ticks: { color: th.text } },
                y: { grid: { color: th.grid }, ticks: { color: th.text,
                  callback: function(v) { return 'R$ ' + Number(v).toFixed(0) + ' mi'; } } } },
      plugins: { legend: { display: true, position: 'top' } }
    }
  });
}

// ── [v2.1.7] THE WACC WHAT-IF — the live client-side calculator ──────────
function initFinWaccWhatIf(tab, waccOfficial, roicVal) {
  var ke = document.getElementById('wacc-ke');
  var kd = document.getElementById('wacc-kd');
  var tax = document.getElementById('wacc-tax');
  var dw = document.getElementById('wacc-dw');
  var out = document.getElementById('wacc-whatif-val');
  var verdict = document.getElementById('wacc-roic-verdict');
  if (!ke || !kd || !tax || !dw || !out) return;

  function recompute() {
    function num(el) {
      var v = parseFloat(String(el.value).replace(',', '.'));
      return isFinite(v) ? v : null;
    }
    var kKe = num(ke), kKd = num(kd), kTax = num(tax), kDw = num(dw);
    if (kKe === null || kKd === null || kTax === null || kDw === null) {
      out.textContent = '—';
      if (verdict) verdict.textContent = '—';
      return;
    }
    var e = Math.max(0, Math.min(100, 100 - kDw)) / 100;
    var d = Math.max(0, Math.min(100, kDw)) / 100;
    var wacc = (kKe / 100) * e + (kKd / 100) * (1 - kTax / 100) * d;
    out.textContent = (wacc * 100).toFixed(2).replace('.', ',') + '%';
    if (verdict && roicVal !== null && roicVal !== undefined) {
      var dPct = (roicVal - wacc) * 100;
      verdict.innerHTML = '<span style="color:' +
        (dPct >= 0 ? 'var(--color-success)' : 'var(--color-danger)') +
        '">' + (dPct >= 0 ? '✓ cria valor' : '⚠ destrói valor') +
        '</span> <span class="muted" style="font-size:11px;">(ROIC ' +
        (roicVal * 100).toFixed(1).replace('.', ',') + '% ' +
        (dPct >= 0 ? 'acima' : 'abaixo') + ' do WACC what-if por ' +
        Math.abs(dPct).toFixed(1).replace('.', ',') + ' p.p.)</span>';
    }
  }
  [ke, kd, tax, dw].forEach(function(el) {
    el.addEventListener('input', recompute);
  });
  recompute();
}

// ── [v1.7.1] DRE waterfall: Receita → Lucro Líquido ──
// Floating-bar Chart.js waterfall with dashed carry-level connectors. All
// data comes from the overview payload (annual periods arrive NEWEST-first,
// quarterly OLDEST-first — the pickers below respect that).

function finWfPick(tab) {
  // Returns {metrics, period_label} for the active mode, or null.
  // [v1.7.1 fix2] Reads the shared tab._finPeriod state (was tab._wf) so
  // the waterfall always follows the same Anual/Trimestral mode as the
  // Trajetória chart and the Tendência table.
  var st = tab._finPeriod;
  if (!st) return null;
  if (st.mode === 'trimestral') {
    var qs = st.quarterly || [];
    if (!qs.length) return null;
    var q = qs[qs.length - 1];  // oldest-first → last = newest
    return { metrics: q.metrics || {}, period_label: String(q.period || '') };
  }
  var as = st.annual || [];
  if (!as.length) return null;
  var a = as[0];               // newest-first → first = newest
  return { metrics: a.metrics || {}, period_label: String(a.period || '') };
}

function finWfSteps(m) {
  // Build the bar chain from the DRE subtotals. Anchors (totals) come from
  // reported codes 3.01/3.03/3.05/3.11; deltas are derived differences, so
  // the chart degrades gracefully when a subtotal is missing (the chain
  // skips that anchor and merges the label).
  // Each step: {label, lo, hi (render span), kind, delta (signed change),
  //             land (running level AFTER the bar — drives the connectors)}.
  function has(v) { return v !== null && v !== undefined && isFinite(v); }
  var rec = m.receita_liquida, lb = m.lucro_bruto, ebit = m.ebit,
      rf = m.resultado_financeiro, ll = m.lucro_liquido;
  if (!has(rec)) return null;

  function span(start, land, label) {
    var d = land - start;
    return { label: label, lo: Math.min(start, land), hi: Math.max(start, land),
             kind: d < 0 ? 'down' : 'up', delta: d, land: land };
  }
  function total(label, val, kind) {
    return { label: label, lo: Math.min(val, 0), hi: Math.max(val, 0),
             kind: kind || 'total', delta: null, val: val, land: val };
  }

  var steps = [total('Receita Líquida', rec)];
  var level = rec;  // running level
  if (has(lb)) {
    steps.push(span(level, lb, 'Custos (CPV)'));
    steps.push(total('Lucro Bruto', lb));
    level = lb;
  }
  if (has(ebit)) {
    steps.push(span(level, ebit, has(lb) ? 'Despesas Operacionais'
                                         : 'Custos + Despesas Oper.'));
    steps.push(total('EBIT', ebit));
    level = ebit;
  }
  if (has(ll)) {
    if (has(ebit) && has(rf)) {
      var ebt = ebit + rf;
      steps.push(span(level, ebt, 'Resultado Financeiro'));
      steps.push(span(ebt, ll, 'Impostos e Outros'));
    } else if (has(ebit)) {
      steps.push(span(level, ll, 'Financeiro, Impostos e Outros'));
    } else {
      steps.push(span(level, ll, 'Custos, Despesas e Impostos'));
    }
    steps.push(total('Lucro Líquido', ll, 'final'));
  }

  steps.carries = steps.map(function(s) { return s.land; });
  return steps;
}

function finWfFmt(v) {
  // Compact pt-BR BRL for axis ticks and tooltips.
  var a = Math.abs(v), sign = v < 0 ? '−' : '';
  function n(x) { return x.toFixed(x >= 100 ? 0 : 1).replace('.', ','); }
  if (a >= 1e12) return sign + 'R$ ' + n(a / 1e12) + ' tri';
  if (a >= 1e9)  return sign + 'R$ ' + n(a / 1e9) + ' bi';
  if (a >= 1e6)  return sign + 'R$ ' + n(a / 1e6) + ' mi';
  if (a >= 1e3)  return sign + 'R$ ' + n(a / 1e3) + ' mil';
  return sign + 'R$ ' + n(a);
}

// Dashed carry-level connectors between consecutive bars.
var finWfConnectorPlugin = {
  id: 'finWfConnectors',
  afterDatasetsDraw: function(chart) {
    var carries = chart.$wfCarries;
    if (!carries) return;
    var meta = chart.getDatasetMeta(0);
    if (!meta || !meta.data || meta.data.length < 2) return;
    var ctx = chart.ctx, yScale = chart.scales.y;
    ctx.save();
    ctx.strokeStyle = chartTheme().text;
    ctx.globalAlpha = 0.55;
    ctx.setLineDash([4, 3]);
    ctx.lineWidth = 1;
    for (var i = 0; i < meta.data.length - 1 && i < carries.length - 1; i++) {
      var el = meta.data[i], next = meta.data[i + 1];
      if (!el || !next || el.x === undefined) continue;
      var y = yScale.getPixelForValue(carries[i]);
      ctx.beginPath();
      ctx.moveTo(el.x + (el.width || 0) / 2, y);
      ctx.lineTo(next.x - (next.width || 0) / 2, y);
      ctx.stroke();
    }
    ctx.restore();
  }
};

function renderFinWaterfall(tab) {
  var canvas = document.getElementById('fin-waterfall-chart');
  if (!canvas) return;
  var picked = finWfPick(tab);
  var steps = picked ? finWfSteps(picked.metrics) : null;
  var periodEl = document.getElementById('fin-wf-period');

  if (!steps || !steps.length) {
    if (periodEl) periodEl.textContent = '';
    if (canvas._chart) { canvas._chart.destroy(); canvas._chart = null; }
    canvas.replaceWith((function() {
      var d = document.createElement('div');
      d.className = 'loading'; d.id = 'fin-waterfall-chart';
      d.textContent = 'Sem dados de DRE para esta visão.';
      return d;
    })());
    return;
  }
  if (periodEl) periodEl.textContent = '— ' + picked.period_label;

  // The no-data path replaces the canvas with a message div (same id) —
  // rebuild a canvas before rendering when toggling back to a mode with data.
  if (canvas.tagName !== 'CANVAS') {
    var c = document.createElement('canvas');
    c.id = 'fin-waterfall-chart';
    c.setAttribute('aria-label', 'Cascata da DRE: da receita líquida ao lucro líquido');
    canvas.replaceWith(c);
    canvas = c;
  }

  var th = chartTheme();
  var COLORS = { total: '#0d9488', final: '#0f766e', down: '#e11d48', up: '#22c55e' };
  var data = steps.map(function(s) { return [s.lo, s.hi]; });
  var colors = steps.map(function(s) { return COLORS[s.kind] || COLORS.total; });

  if (canvas._chart) canvas._chart.destroy();
  var chart = new Chart(canvas.getContext('2d'), {
    type: 'bar',
    data: {
      labels: steps.map(function(s) { return s.label; }),
      datasets: [{
        label: 'DRE',
        data: data,
        backgroundColor: colors,
        borderWidth: 0,
        barPercentage: 0.62,
        categoryPercentage: 0.82
      }]
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: function(ctx) {
              var s = steps[ctx.dataIndex];
              if (!s) return '';
              if (s.kind === 'total' || s.kind === 'final') {
                return ' ' + s.label + ': ' + finWfFmt(s.val);
              }
              return ' ' + s.label + ': ' + (s.delta <= 0 ? '−' : '+') +
                     finWfFmt(Math.abs(s.delta));
            }
          }
        }
      },
      scales: {
        x: { grid: { color: th.grid }, ticks: { color: th.text, maxRotation: 40,
              minRotation: 0, autoSkip: false, font: { size: 11 } } },
        y: { grid: { color: th.grid }, ticks: { color: th.text,
              callback: function(v) { return finWfFmt(v); } } }
      }
    },
    plugins: [finWfConnectorPlugin]
  });
  chart.$wfCarries = steps.carries;
  canvas._chart = chart;
}

// [v1.7.1 fix1] finRow/finRowPct removed — every Visão Geral table now
// either carries a REAL Δ (finRowDelta: Resultado/Balanço/Fluxo de Caixa) or
// is single-column (finRow1/finRowPct1: Margens, WACC, DuPont, Altman). The
// old finRow/finRowPct hardcoded a "—" placeholder in the third cell.

// [v1.3 fix 1] Row with Δ 1A (latest TTM vs TTM one year ago), colored green/red.
function finRowDelta(label, value, prev) {
  var v = value !== null && value !== undefined ? fmtCompact(value) : '—';
  var delta = fmtPctColored(deltaVs(value, prev));
  return '<tr><td>' + label + '</td><td class="val">' + v + '</td><td class="pct">' + delta + '</td></tr>';
}
function deltaVs(v, prev) {
  if (v === null || v === undefined || prev === null || prev === undefined || prev === 0) return null;
  return (v - prev) / Math.abs(prev);
}
// None-safe numeric helpers (null propagates instead of becoming NaN).
function numAdd(a, b) {
  return (a === null || a === undefined || b === null || b === undefined) ? null : (a + b);
}
function numSub(a, b) {
  return (a === null || a === undefined || b === null || b === undefined) ? null : (a - b);
}
// [WebUI v1.3 fix 2] Single-column row helpers (Margens / WACC / DuPont /
// Altman boxes) — these tables carry no Δ, so no trailing "—" cell.
function finRow1(label, value, type) {
  var v;
  if (type === 'brl') v = value !== null && value !== undefined ? fmtCompact(value) : '—';
  else v = value !== null && value !== undefined ? Number(value).toFixed(2).replace('.', ',') : '—';
  return '<tr><td>' + label + '</td><td class="val">' + v + '</td></tr>';
}
function finRowPct1(label, value, chip) {
  var v = value !== null && value !== undefined ? (value * 100).toFixed(2).replace('.', ',') + '%' : '—';
  // [v1.5] zero → yellow (was green).
  var color = value === null || value === undefined ? '' :
    (value < 0 ? 'var(--color-danger)' : (value > 0 ? 'var(--color-success)' : 'var(--color-warning)'));
  // [WebUI 2.0.1] The optional chip (the ROE/ROA/ROIC rows of the Margens
  // table — the user's ask: "ROE and ROA didnt get the color scheme,
  // also add ROIC here") wears the profitability ladder the Retornos
  // grid wears, shipped server-side in the payload's margin_chips. When
  // present it replaces the plain sign-colored value.
  var inner = (chip && chip.bg)
    ? '<span class="dpa-chip" style="background:' + safeColor(chip.bg) +
      ';color:' + safeColor(chip.color) + '"' +
      (chip.range ? ' title="Faixa: ' + valEsc(chip.range) + '"' : '') + '>' + valEsc(v) + '</span>'
    : v;
  return '<tr><td>' + label + '</td><td class="val"' + (color && !(chip && chip.bg) ? ' style="color:' + color + '"' : '') + '>' + inner + '</td></tr>';
}

function renderFinTrajChart(tab) {
  // [v1.7.1 fix1] Trajetória bars (Receita/EBITDA/Lucro) for the shared
  // Anual | Trimestral mode. Anual adds the Dec-31 price overlay (right
  // axis); Trimestral has no quarterly price series in the payload, so the
  // overlay is simply omitted. No-data mode mirrors the waterfall card
  // (canvas ↔ message div swap, same id).
  var st = tab._finPeriod; if (!st) return;
  var canvas = document.getElementById('fin-trend-chart');
  if (!canvas) return;
  var titleEl = document.getElementById('fin-traj-title');
  var periods, yearEndPrices = null;
  if (st.mode === 'trimestral') {
    periods = st.quarterly || [];                  // already oldest-first
    if (titleEl) titleEl.textContent = 'Trajetória Trimestral';
  } else {
    periods = (st.annual || []).slice().reverse(); // newest-first → oldest-first
    if (titleEl) titleEl.textContent = 'Trajetória Anual';
    yearEndPrices = st.yearEndPrices;
  }

  if (!periods.length) {
    if (canvas._chart) { canvas._chart.destroy(); canvas._chart = null; }
    canvas.replaceWith((function() {
      var d = document.createElement('div');
      d.className = 'loading'; d.id = 'fin-trend-chart';
      d.textContent = 'Sem dados de trajetória para esta visão.';
      return d;
    })());
    return;
  }
  // Rebuild the canvas when toggling back from a no-data swap.
  if (canvas.tagName !== 'CANVAS') {
    var c = document.createElement('canvas');
    c.id = 'fin-trend-chart';
    c.setAttribute('aria-label', 'Trajetória: receita, EBITDA e lucro por período');
    canvas.replaceWith(c);
    canvas = c;
  }

  var th = chartTheme();
  if (canvas._chart) canvas._chart.destroy();
  var labels = periods.map(function(p) { return p.period || ''; });
  var receitas = periods.map(function(p) { return ((p.metrics || {}).receita_liquida || 0) / 1e6; });
  var ebitdas = periods.map(function(p) { return ((p.metrics || {}).ebitda || 0) / 1e6; });
  var lucros = periods.map(function(p) { return ((p.metrics || {}).lucro_liquido || 0) / 1e6; });
  // Price overlay (Anual only): Dec-31 close per year (right axis), dashed.
  var hasPrices = !!(yearEndPrices && Object.keys(yearEndPrices).length > 0);
  var prices = hasPrices ? labels.map(function(y) { return yearEndPrices[y] !== undefined ? yearEndPrices[y] : null; }) : [];
  var priceShown = hasPrices && prices.some(function(p) { return p !== null && p !== undefined; });

  var datasets = [
    { label: 'Receita', data: receitas, backgroundColor: '#f59e0b', borderWidth: 0, yAxisID: 'y', order: 3 },
    { label: 'EBITDA', data: ebitdas, backgroundColor: '#d946a0', borderWidth: 0, yAxisID: 'y', order: 3 },
    { label: 'Lucro Líquido', data: lucros, backgroundColor: '#a855f7', borderWidth: 0, yAxisID: 'y', order: 3 }
  ];
  if (priceShown) {
    datasets.push({ label: 'Preço (R$)', data: prices, type: 'line', borderColor: '#0d9488',
      backgroundColor: '#0d9488', borderDash: [5, 5], fill: false, tension: 0.3,
      pointRadius: 3, yAxisID: 'y1', order: 0 });
  }
  var scales = {
    x: { grid: { color: th.grid }, ticks: { color: th.text } },
    y: { grid: { color: th.grid }, ticks: { color: th.text, callback: function(v) { return 'R$ ' + Number(v).toFixed(0) + ' mi'; } },
         title: { display: true, text: 'R$ (mi)' } }
  };
  if (priceShown) {
    scales.y1 = { position: 'right', grid: { drawOnChartArea: false },
      ticks: { color: th.text, callback: function(v) { return 'R$ ' + Number(v).toFixed(2).replace('.', ','); } },
      title: { display: true, text: 'Preço (R$)' } };
  }

  canvas._chart = new Chart(canvas.getContext('2d'), {
    type: 'bar',
    data: { labels: labels, datasets: datasets },
    options: { responsive: true, maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      scales: scales,
      plugins: { legend: { display: true, position: 'top' } }
    }
  });
}

function renderFinTrendTable(tab) {
  // [v1.7.1 fix1] Tendência table for the shared Anual | Trimestral mode.
  // Rows are the same 4 flow metrics; deltas are vs the previous column
  // (YoY in Anual, QoQ in Trimestral). Quarters arrive oldest-first; annual
  // periods arrive newest-first and are flipped.
  var st = tab._finPeriod; if (!st) return;
  var wrap = document.getElementById('fin-trend-table-wrap');
  if (!wrap) return;
  var titleEl = document.getElementById('fin-trend-title');
  var periods = st.mode === 'trimestral' ? (st.quarterly || [])
                                            : (st.annual || []).slice().reverse();
  if (titleEl) titleEl.textContent = st.mode === 'trimestral' ? 'Tendência Trimestral' : 'Tendência Anual';
  if (!periods.length) {
    wrap.innerHTML = '<div class="loading">Sem dados para esta visão.</div>';
    return;
  }
  var html = '<div style="overflow-x: auto;"><table class="price-table fin-wide-table fin-trend-table"><thead><tr><th>Métrica</th>';
  periods.forEach(function(p) {
    html += '<th>' + (p.period || '') + '</th>';
  });
  html += '</tr></thead><tbody>';
  var qMetrics = [
    ['Receita Líquida', 'receita_liquida'],
    ['Lucro Bruto', 'lucro_bruto'],
    ['EBITDA', 'ebitda'],
    ['Lucro Líquido', 'lucro_liquido'],
  ];
  qMetrics.forEach(function(qm) {
    html += '<tr><td>' + qm[0] + '</td>';
    var prev = null;
    periods.forEach(function(p) {
      var val = (p.metrics || {})[qm[1]];
      var delta = '';
      if (prev !== null && val !== null && prev !== null && prev > 0) {
        var pct = (val - prev) / prev;
        delta = ' <span style="font-size:10px;color:' + (pct < 0 ? 'var(--color-danger)' : 'var(--color-success)') + '">' + (pct >= 0 ? '+' : '') + (pct * 100).toFixed(1).replace('.', ',') + '%</span>';
      }
      html += '<td class="val">' + fmtCompact(val) + delta + '</td>';
      prev = val;
    });
    html += '</tr>';
  });
  html += '</tbody></table></div>';
  wrap.innerHTML = html;
}

function finPeriodPillsHtml() {
  // Shared Anual/Trimestral pills — used by BOTH the Trajetória card and the
  // Tendência table. No 'active' class here; syncFinPeriodPills() sets it
  // right after the pane renders (default mode comes from the data).
  return '<div class="prov-pills fin-period-pills">' +
         '<button type="button" class="prov-pill" data-fp-mode="anual">Anual</button>' +
         '<button type="button" class="prov-pill" data-fp-mode="trimestral">Trimestral</button>' +
         '</div>';
}

function syncFinPeriodPills(tab) {
  // [v1.7.1 fix2] Syncs EVERY Anual/Trimestral pill group on the pane — the
  // waterfall pills (.fin-wf-pills, data-wf-mode) AND the Trajetória/
  // Tendência pills (.fin-period-pills, data-fp-mode) — so all three cards
  // always show the same active mode.
  Array.prototype.forEach.call(
    tab.querySelectorAll('.fin-period-pills .prov-pill, .fin-wf-pills .prov-pill'),
    function(p) {
      var m = p.getAttribute('data-fp-mode') || p.getAttribute('data-wf-mode');
      p.classList.toggle('active', m === tab._finPeriod.mode);
    });
}

// ── Financials subtab: Demonstrações ──
// [v1.3 fix 1] One fetch per period type (all 5 statements in a single payload);
// switching Completo/BPA/BPP/DRE/DFC/DVA re-renders from cached data.
// Quarterly values are STANDALONE quarters; annual = DFP years (2016+).
window.initFinDemonstracoes = function(ticker) {
  var tab = document.getElementById('tab-fin-demonstracoes'); if (!tab) return;
  tab._finState = { statement: 'balanco', subview: 'completo', period: 'annual' };
  tab._finData = {};  // {period: payload} — cached fetches
  renderFinDemonstracoes(tab, ticker);
};

function renderFinDemonstracoes(tab, ticker) {
  var state = tab._finState;
  var html = '';

  // Controls: statement type + subview + period toggle
  html += '<div class="fib-controls">';
  html += '<label>Declaração: <select id="fin-statement" onchange="updateFinDemo()">';
  html += '<option value="balanco"' + (state.statement === 'balanco' ? ' selected' : '') + '>Balanço</option>';
  html += '<option value="dre"' + (state.statement === 'dre' ? ' selected' : '') + '>DRE</option>';
  html += '<option value="dfc"' + (state.statement === 'dfc' ? ' selected' : '') + '>DFC</option>';
  html += '<option value="dva"' + (state.statement === 'dva' ? ' selected' : '') + '>DVA</option>';
  html += '</select></label>';

  if (state.statement === 'balanco') {
    html += '<label>Visão: <select id="fin-subview" onchange="updateFinDemo()">';
    html += '<option value="completo"' + (state.subview === 'completo' ? ' selected' : '') + '>Completo (BPA+BPP)</option>';
    html += '<option value="bpa"' + (state.subview === 'bpa' ? ' selected' : '') + '>BPA — Ativo</option>';
    html += '<option value="bpp"' + (state.subview === 'bpp' ? ' selected' : '') + '>BPP — Passivo + PL</option>';
    html += '</select></label>';
  }

  html += '<label>Período: <select id="fin-period" onchange="updateFinDemo()">';
  html += '<option value="annual"' + (state.period === 'annual' ? ' selected' : '') + '>Anual</option>';
  html += '<option value="quarterly"' + (state.period === 'quarterly' ? ' selected' : '') + '>Trimestral</option>';
  html += '</select></label>';
  html += '</div>';

  html += '<div id="fin-demo-content"><div class="loading">Carregando...</div></div>';
  tab.innerHTML = html;

  // Cached fetch — one payload per period type covers all subviews.
  if (tab._finData[state.period]) {
    renderFinStatements(tab, ticker, tab._finData[state.period]);
    return;
  }
  var periods = state.period === 'annual' ? 10 : 20;
  fetch('/api/webui/company/' + encodeURIComponent(ticker) + '/financials-statements?period=' + state.period + '&periods=' + periods + '&_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(data) {
      tab._finData[state.period] = data;
      renderFinStatements(tab, ticker, data);
    })
    .catch(function(err) {
      document.getElementById('fin-demo-content').innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
}

// [v1.5] updateFinDemo reads the ticker from the panel's data-ticker
// attribute — the old onchange="updateFinDemo('<ticker>')" interpolated the
// ticker into an inline JS handler (B77; safe now that routes validate the
// ticker, but the pattern is gone anyway).
window.updateFinDemo = function() {
  var tab = document.getElementById('tab-fin-demonstracoes');
  if (!tab) return;
  var ticker = tab.getAttribute('data-ticker') || '';
  tab._finState.statement = document.getElementById('fin-statement').value;
  var subSel = document.getElementById('fin-subview');
  if (subSel) tab._finState.subview = subSel.value;
  tab._finState.period = document.getElementById('fin-period').value;
  renderFinDemonstracoes(tab, ticker);
};

function renderFinStatements(tab, ticker, data) {
  var content = document.getElementById('fin-demo-content');
  if (!content) return;
  var state = tab._finState;
  if (data._error) { content.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>'; return; }
  // [v1.5] Kill the previous view's charts before re-render (leak fix).
  destroyChartsIn(content);

  var labels = data.labels || [];
  var dates = data.dates || [];
  var stmts = data.statements || {};
  var html = '';

  var viewKey = state.statement === 'balanco' ? state.subview : state.statement;
  var titles = {
    completo: 'Balanço Completo — BPA + BPP',
    bpa: 'BPA — Ativo',
    bpp: 'BPP — Passivo + PL',
    dre: 'DRE — Demonstração do Resultado',
    dfc: 'DFC — Fluxo de Caixa',
    dva: 'DVA — Valor Adicionado'
  };
  var periodLabel = data.period_type === 'quarterly' ? 'Comparativo Trimestral' : 'Comparativo Anual';

  // [WebUI v1.3 fix 2] Statement-specific charts (reference: PETR4 financials
  // dashboard). Each view gets its own set of charts — balanço: stacked
  // absolute + % composition; DRE: Receita/EBITDA/Lucro + margens; DFC:
  // grouped + stacked + FCO vs Lucro Líquido; DVA: VA Bruta/Líquida/Total
  // lines. Series are pulled from the same statement rows the table shows.
  var chartDefs = buildFinStmtChartDefs(viewKey, stmts);
  if (chartDefs.length > 0) {
    html += '<div class="fin-charts-grid">';
    chartDefs.forEach(function(def, i) {
      html += '<div class="chart-section fin-chart-card"><div class="chart-header"><div class="reg-title">' + def.title + '</div></div>';
      html += '<div class="chart-container"><canvas id="fin-stmt-chart-' + i + '"></canvas></div></div>';
    });
    html += '</div>';
  }

  // Table (merged rows for Completo; single statement otherwise)
  var rows;
  if (state.statement === 'balanco') {
    if (state.subview === 'bpa') rows = ((stmts.BPA || {}).rows || []);
    else if (state.subview === 'bpp') rows = ((stmts.BPP || {}).rows || []);
    else rows = (((stmts.BPA || {}).rows || []).concat(((stmts.BPP || {}).rows) || []));
  } else {
    rows = ((stmts[state.statement.toUpperCase()] || {}).rows || []);
  }

  if (!rows || rows.length === 0) {
    content.innerHTML = '<div class="loading">Sem dados para ' + titles[viewKey] + '</div>';
    return;
  }

  html += '<div class="reg-table">';
  html += '<div class="reg-title">' + titles[viewKey] + ' — ' + periodLabel + '</div>';
  html += '<div class="fin-stmt-scroll">';
  // [WebUI v1.3 fix 2] table-layout: fixed + colgroup (84px Código / 220px
  // Descrição, see app.css) — auto layout let the Código column stretch wide
  // when the ANNUAL table (fewer columns) was stretched to the container.
  // The inline min-width (frozen cols + 88px per period) keeps every period
  // column wide enough for the values; extra space spreads only over periods.
  html += '<table class="fin-stmt-table" style="min-width:' + (304 + labels.length * 88) + 'px">';
  html += '<colgroup><col style="width:84px"><col style="width:220px"></colgroup>';
  html += '<thead><tr>';
  html += '<th class="frozen-col">Código</th>';
  html += '<th class="frozen-col2">Descrição</th>';
  // [WebUI v1.3 fix 4] Period columns flow oldest → newest (left → right).
  labels.forEach(function(lab, i) {
    var d = dates[i] ? fmtDate(dates[i]) : '';
    html += '<th class="period-col" title="' + (d || lab) + '">' + lab + '</th>';
  });
  html += '</tr></thead><tbody>';

  // Rows grouped by section — emit a section header row on section change.
  var lastSection = null;
  rows.forEach(function(row) {
    if (row.section && row.section !== lastSection) {
      lastSection = row.section;
      html += '<tr class="section-row"><td colspan="2" class="frozen-sec">\u2014 ' + row.section + ' \u2014</td>';
      labels.forEach(function() { html += '<td class="sec-fill"></td>'; });
      html += '</tr>';
    }
    html += '<tr><td class="frozen-col">' + esc(row.codigo || '') + '</td>';
    html += '<td class="frozen-col2" title="' + esc(row.label || '') + '">' + esc(row.label || '') + '</td>';
    (row.values || []).forEach(function(v) {
      var cls = 'val';
      if (v !== null && v !== undefined && v < 0) cls += ' neg';
      html += '<td class="' + cls + '">' + fmtCompact(v) + '</td>';
    });
    html += '</tr>';
  });

  html += '</tbody></table></div></div>';
  content.innerHTML = html;

  chartDefs.forEach(function(def, i) {
    var cv = document.getElementById('fin-stmt-chart-' + i);
    if (cv) renderFinStmtChartDef(cv, def, labels);
  });
}

// ── Statement-specific chart machinery [WebUI v1.3 fix 2] ──
// Reference: PETR4 financials dashboard — each statement view gets its own
// charts (types, series and colors mirror the dashboard).

// Values array of a statement row, by codigo. keys = statement keys to search
// (e.g. ['BPA','BPP']). Returns null when the account doesn't exist.
function stmtRow(stmts, keys, code) {
  for (var i = 0; i < keys.length; i++) {
    var rows = ((stmts[keys[i]] || {}).rows) || [];
    for (var j = 0; j < rows.length; j++) {
      if (rows[j].codigo === code) return rows[j].values || [];
    }
  }
  return null;
}
// [WebUI v1.3 fix 4] Row values are OLDEST-FIRST (service normalizes both
// annual and quarterly) — just scale, no reversal.
function finSer(vals, div) {
  if (!vals) return null;
  var d = div || 1e6;
  return vals.map(function(v) { return (v === null || v === undefined) ? null : v / d; });
}
function finHasData(series) {
  return series.some(function(s) { return s && s.some(function(v) { return v !== null && v !== undefined; }); });
}
// Element-wise null-propagating arithmetic (series share the label order).
function finAdd(a, b) {
  if (!a || !b) return null;
  return a.map(function(v, i) { return (v === null || v === undefined || b[i] === null || b[i] === undefined) ? null : v + b[i]; });
}
function finRatio(num, den) {
  if (!num || !den) return null;
  return num.map(function(v, i) { return (v === null || v === undefined || !den[i]) ? null : v / den[i] * 100; });
}
// Normalize series to 100% of the per-period total (composition charts).
// [v1.7.1 fix1] Null-tolerant: the finHasData guards in buildFinStmtChartDefs
// use ANY-series semantics, but this helper indexed series[0].data directly —
// a company missing one composition code (e.g. no 2.01/2.02 breakdown while
// 2.03 exists) crashed the whole Demonstrações pane with "Cannot read
// properties of null (reading 'length')". Missing series now join as
// all-null so the chart renders the present ones.
function finPctStack(series) {
  var n = 0, i;
  for (i = 0; i < series.length; i++) {
    if (series[i] && series[i].data) { n = series[i].data.length; break; }
  }
  if (!n) return series;
  series = series.map(function(s) {
    return { label: s.label, color: s.color,
             data: (s && s.data) ? s.data : new Array(n).fill(null) };
  });
  var totals = [];
  for (i = 0; i < n; i++) {
    var t = 0, any = false;
    series.forEach(function(s) { var v = s.data[i]; if (v !== null && v !== undefined) { t += v; any = true; } });
    totals.push(any && t > 0 ? t : null);
  }
  return series.map(function(s) {
    return { label: s.label, color: s.color, data: s.data.map(function(v, i) { return (v !== null && v !== undefined && totals[i]) ? v / totals[i] * 100 : null; }) };
  });
}

// Chart definitions per view. Each def: {title, type, stacked, pctStacked,
// yTitle, unit, series:[{label,data,color}], lineOverlay?}.
function buildFinStmtChartDefs(viewKey, stmts) {
  var defs = [];
  function ser(code, keys, div) { return finSer(stmtRow(stmts, keys, code), div); }

  if (viewKey === 'completo') {
    // [WebUI v1.5] Ativo and Passivo+PL are SEPARATE chart pairs. The old
    // 5-series stack mixed BOTH balance sides (AC+ANC+PC+PNC+PL = 2× Ativo),
    // so every % Composição segment rendered at HALF its true share and the
    // absolute bars reached 2× company size.
    var ac = ser('1.01', ['BPA']), anc = ser('1.02', ['BPA']);
    var pc = ser('2.01', ['BPP']), pnc = ser('2.02', ['BPP']), plc = ser('2.03', ['BPP']);
    if (finHasData([ac, anc])) {
      var at = [
        { label: 'Ativo Circulante', data: ac, color: '#1e3a5f' },
        { label: 'Ativo Não Circulante', data: anc, color: '#60a5fa' }
      ];
      defs.push({ title: 'Ativo — Absoluto', stacked: true, yTitle: 'R$ (mi)', unit: 'mi', series: at });
      defs.push({ title: 'Ativo — % Composição', stacked: true, pctStacked: true, yTitle: '%', unit: 'pct', series: finPctStack(at) });
    }
    if (finHasData([pc, pnc, plc])) {
      var pa = [
        { label: 'Passivo Circulante', data: pc, color: '#991b1b' },
        { label: 'Passivo Não Circulante', data: pnc, color: '#fca5a5' },
        { label: 'Patrimônio Líquido', data: plc, color: '#22c55e' }
      ];
      defs.push({ title: 'Passivo + PL — Absoluto', stacked: true, yTitle: 'R$ (mi)', unit: 'mi', series: pa });
      defs.push({ title: 'Passivo + PL — % Composição', stacked: true, pctStacked: true, yTitle: '%', unit: 'pct', series: finPctStack(pa) });
    }
  } else if (viewKey === 'bpa') {
    var ac = ser('1.01', ['BPA']), anc = ser('1.02', ['BPA']);
    if (finHasData([ac, anc])) {
      var at = [
        { label: 'Ativo Circulante', data: ac, color: '#1e3a5f' },
        { label: 'Ativo Não Circulante', data: anc, color: '#60a5fa' }
      ];
      defs.push({ title: 'Ativo — Absoluto', stacked: true, yTitle: 'R$ (mi)', unit: 'mi', series: at });
      defs.push({ title: 'Ativo — % Composição', stacked: true, pctStacked: true, yTitle: '%', unit: 'pct', series: finPctStack(at) });
    }
    if (finHasData([ac])) defs.push({ title: 'Ativo Circulante', stacked: true, yTitle: 'R$ (mi)', unit: 'mi', series: [{ label: 'Ativo Circulante', data: ac, color: '#1e3a5f' }] });
    if (finHasData([anc])) defs.push({ title: 'Ativo Não Circulante', stacked: true, yTitle: 'R$ (mi)', unit: 'mi', series: [{ label: 'Ativo Não Circulante', data: anc, color: '#60a5fa' }] });
  } else if (viewKey === 'bpp') {
    var pc = ser('2.01', ['BPP']), pnc = ser('2.02', ['BPP']), pl = ser('2.03', ['BPP']);
    if (finHasData([pc, pnc, pl])) {
      var pa = [
        { label: 'Passivo Circulante', data: pc, color: '#991b1b' },
        { label: 'Passivo Não Circulante', data: pnc, color: '#fca5a5' },
        { label: 'Patrimônio Líquido', data: pl, color: '#22c55e' }
      ];
      defs.push({ title: 'Passivo + PL — Absoluto', stacked: true, yTitle: 'R$ (mi)', unit: 'mi', series: pa });
      defs.push({ title: 'Passivo + PL — % Composição', stacked: true, pctStacked: true, yTitle: '%', unit: 'pct', series: finPctStack(pa) });
    }
    if (finHasData([pc])) defs.push({ title: 'Passivo Circulante', stacked: true, yTitle: 'R$ (mi)', unit: 'mi', series: [{ label: 'Passivo Circulante', data: pc, color: '#991b1b' }] });
    if (finHasData([pnc])) defs.push({ title: 'Passivo Não Circulante', stacked: true, yTitle: 'R$ (mi)', unit: 'mi', series: [{ label: 'Passivo Não Circulante', data: pnc, color: '#fca5a5' }] });
  } else if (viewKey === 'dre') {
    var rec = ser('3.01', ['DRE']), brut = ser('3.03', ['DRE']), ebit = ser('3.05', ['DRE']), ll = ser('3.11', ['DRE']);
    // EBITDA = EBIT + D&A (D&A from DFC indirect 6.01.01.02 / direct 6.02.01.02).
    var da = ser('6.01.01.02', ['DFC']);
    if (!finHasData([da])) da = ser('6.02.01.02', ['DFC']);
    var ebitda = finAdd(ebit, da);
    if (finHasData([rec, ebitda, ll])) {
      defs.push({ title: 'Receita, EBITDA e Lucro — DRE', yTitle: 'R$ (mi)', unit: 'mi', series: [
        { label: 'Receita Líquida', data: rec, color: '#f59e0b' },
        { label: 'EBITDA', data: ebitda, color: '#d946a0' },
        { label: 'Lucro Líquido', data: ll, color: '#a855f7' }
      ]});
    }
    var mB = finRatio(brut, rec), mL = finRatio(ll, rec), mE = finRatio(ebit, rec), mEd = finRatio(ebitda, rec);
    if (finHasData([mB, mL, mE, mEd])) {
      defs.push({ title: 'Evolução das Margens', yTitle: 'Margem (%)', unit: 'pct', series: [
        { label: 'Marg. Bruta', data: mB, color: '#7f1d1d' },
        { label: 'Marg. Líquida', data: mL, color: '#be123c' },
        { label: 'Marg. EBIT', data: mE, color: '#f9a8d4' },
        { label: 'Marg. EBITDA', data: mEd, color: '#fbcfe8' }
      ]});
    }
  } else if (viewKey === 'dfc') {
    var fco = ser('6.01', ['DFC']), fci = ser('6.02', ['DFC']), fcf = ser('6.03', ['DFC']);
    if (finHasData([fco, fci, fcf])) {
      var fl = [
        { label: 'FCO', data: fco, color: '#0891b2' },
        { label: 'FCI', data: fci, color: '#ea580c' },
        { label: 'FCF', data: fcf, color: '#e11d48' }
      ];
      defs.push({ title: 'FCO, FCI e FCF por Período', yTitle: 'R$ (mi)', unit: 'mi', series: fl });
      defs.push({ title: 'Fluxos de Caixa Consolidados', stacked: true, yTitle: 'R$ (mi)', unit: 'mi', series: fl });
    }
    var llD = ser('3.11', ['DRE']);
    if (finHasData([fco, llD])) {
      defs.push({ title: 'Divergência FCO vs Lucro Líquido', yTitle: 'R$ (mi)', unit: 'mi',
        series: [{ label: 'FCO', data: fco, color: '#0891b2' }],
        lineOverlay: { label: 'Lucro Líquido', data: llD, color: '#a855f7' } });
    }
  } else if (viewKey === 'dva') {
    // New CVM taxonomy: 7.04 VA Bruto / 7.06 VA Líquido / 7.08 Total a
    // Distribuir (old-taxonomy fallbacks 7.03 / 7.05 / 7.07).
    var vaB = ser('7.04', ['DVA'], 1e9); if (!finHasData([vaB])) vaB = ser('7.03', ['DVA'], 1e9);
    var vaL = ser('7.06', ['DVA'], 1e9); if (!finHasData([vaL])) vaL = ser('7.05', ['DVA'], 1e9);
    var tot = ser('7.08', ['DVA'], 1e9); if (!finHasData([tot])) tot = ser('7.07', ['DVA'], 1e9);
    if (finHasData([vaB, vaL, tot])) {
      defs.push({ title: 'Geração de Valor Adicionado por Período', type: 'line', yTitle: 'R$ (bi)', unit: 'bi', series: [
        { label: 'VA Bruta', data: vaB, color: '#0d9488' },
        { label: 'VA Líquida', data: vaL, color: '#f59e0b' },
        { label: 'Total a Distribuir', data: tot, color: '#3b82f6' }
      ]});
    }
  }
  return defs;
}

function renderFinStmtChartDef(canvas, def, labels) {
  var th = chartTheme();
  if (canvas._chart) { try { canvas._chart.destroy(); } catch (e) { /* noop */ } }
  // [WebUI v1.3 fix 4] Labels are OLDEST-FIRST (service) — table and charts
  // share the same left → right chronological order.
  var chartLabels = labels;
  var datasets = def.series.map(function(s) {
    if (def.type === 'line') {
      return { label: s.label, data: s.data, borderColor: s.color, backgroundColor: s.color,
               fill: false, tension: 0.3, pointRadius: 2, borderWidth: 2 };
    }
    return { label: s.label, data: s.data, backgroundColor: s.color, borderWidth: 0 };
  });
  if (def.lineOverlay) {
    datasets.push({ label: def.lineOverlay.label, data: def.lineOverlay.data, type: 'line',
      borderColor: def.lineOverlay.color, backgroundColor: def.lineOverlay.color,
      fill: false, tension: 0.3, pointRadius: 2, order: 0 });
  }
  var yTicks = { color: th.text };
  if (def.unit === 'pct') yTicks.callback = function(v) { return Number(v).toFixed(0) + '%'; };
  else if (def.unit === 'bi') yTicks.callback = function(v) { return 'R$ ' + Number(v).toFixed(1).replace('.', ',') + ' bi'; };
  else yTicks.callback = function(v) { return 'R$ ' + Number(v).toFixed(0) + ' mi'; };
  var y = { stacked: !!def.stacked, grid: { color: th.grid }, ticks: yTicks, title: { display: true, text: def.yTitle } };
  if (def.pctStacked) { y.min = 0; y.max = 100; y.ticks.stepSize = 25; }
  // [v1.19 fix 1] Quarterly labels ("4T2024") are too wide for the chart
  // cards, so Chart.js autoSkip silently thinned them to every OTHER label —
  // which landed on the 4T/2T positions only and read as "charts display
  // data just for 4T and 2T" (the bars were all there; the AXIS only named
  // those quarters — the table below, horizontally scrollable, showed every
  // column, which is why only the charts looked wrong). Annual "2016" labels
  // always fit, so only Trimestral was affected. Fix: abbreviate the tick
  // text ("4T2024" → "4T24") and rotate instead of skipping — every quarter
  // stays labeled.
  var xTicks = { color: th.text, maxTicksLimit: 14 };
  if (labels.length && /^\dT\d{4}$/.test(String(labels[0]))) {
    xTicks = {
      color: th.text,
      autoSkip: false,
      minRotation: 0,
      maxRotation: 90,
      callback: function(v, idx) {
        var m = /^(\dT)(\d{2})(\d{2})$/.exec(String(labels[idx]));
        return m ? m[1] + m[3] : String(labels[idx]);
      }
    };
  }
  canvas._chart = new Chart(canvas.getContext('2d'), {
    type: def.type === 'line' ? 'line' : 'bar',
    data: { labels: chartLabels, datasets: datasets },
    options: { responsive: true, maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      scales: {
        x: { stacked: !!def.stacked, grid: { color: th.grid }, ticks: xTicks },
        y: y
      },
      plugins: { legend: { display: true, position: 'top' } }
    }
  });
}

// ═══════════════════════════════════════════════════════════════════════
// ── Valuation tab [WebUI v1.4] ─────────────────────────────────────────
// 5 lazy subtabs (Visão Geral / Múltiplos / Valor Intrínseco / Fundamentos
// / Todas as métricas). Each fetches its own JSON endpoint ONCE
// (panel._loaded guard); the server reuses the static dashboard's report
// builders, so overview/multiples/intrinsic payloads are lists of generic
// "section" dicts rendered by valSectionHtml below. Fundamentals uses a
// grouped payload; all-metrics uses a category-grouped payload.
// [v1.4 fix1] Tooltips on every item — KPI cards, two_column blocks,
// table first columns, ratio grids, heatmaps and all-metrics rows show
// the PT-BR formula on hover (ⓘ marker; title attribute).
// [v1.4 fix2] (a) Signed-value coloring everywhere (financials parity):
// negative numbers red; % values green (+) / red (−) / yellow (0).
// (b) Múltiplos + Fundamentos render as NESTED subtabs (renderValGrouped):
// Múltiplos → Preço | EBIT/EBITDA | EV | Menos Comuns; Fundamentos →
// Rentabilidade (Retornos | Margens) | Liquidez e Alavancagem (Liquidez |
// Endividamento) | Eficiência e Crescimento. (c) Todas as métricas:
// all groups collapsed by default.

window.loadValSubtab = function(sub) {
  // [v2.0.15] Panel-ID normalization (the openai review's P1 + the user's
  // "O carregamento não terminou em 3 min" report): the nav/subtab id is
  // `red_flags` (underscore — nav.py's entry id, what pages.py passes as
  // active_sub and Alpine's x-show compares), but the template panel is
  // `tab-val-red-flags` (hyphen). v2.0.14 built 'tab-val-' + sub =
  // 'tab-val-red_flags', found nothing, and returned SILENTLY — the
  // subtab stayed on its loading placeholder forever (no fetch, no error,
  // no watchdog — the pane was simply never wired). Same explicit
  // resolution the financeiro loader (loadFinSubtab's red_flags branch)
  // already does for its hyphenated panel.
  var panel = document.getElementById(
    sub === 'red_flags' ? 'tab-val-red-flags' : 'tab-val-' + sub);
  // [v2.0.2] _loading — the in-flight guard (the loadOptSubtab pattern): a
  // second call while the fetch is out must never start a DUPLICATE engine
  // computation (the 2.0.1 double-fetch class: bootCompanyTabs fired on
  // every settle — the identity card + the tab fragment — and both settles
  // started the same heavy build before _loaded ever landed).
  if (!panel || panel._loaded || panel._loading) return;
  var ticker = panel.getAttribute('data-ticker');
  if (!ticker) return;
  panel._loading = true;
  var gen = (panel._gen = (panel._gen || 0) + 1);   // [v2.0.8] this flight's token
  // [v1.5] _loaded is set only AFTER a successful render — the old code set
  // it before the fetch, so a failed subtab could never be retried.
  // [v1.7] Fetches through the generic adapter endpoint (/sections/<key>)
  // — same payload, now dispatched + contract-checked by the registry.
  fetch('/api/webui/company/' + encodeURIComponent(ticker) + '/sections/valuation:' + sub + '?_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(data) {
      panel._loading = false;
      // [v2.0.8] (a) a superseded request renders nothing — the
      // watchdog's Tentar novamente (or a newer load on the same
      // pane) bumps _gen and this flight's token went stale; (b) a
      // structured _error payload does NOT mark the pane loaded
      // (the old code set _loaded before rendering, so a failed
      // source kept the pane 'loaded' forever and the retry was
      // refused — the external review round's finding).
      if (gen !== (panel._gen || 0)) return;
      if (data && data._error) {
        panel.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>';
        return;
      }
      panel._loaded = true;
      renderValSubtab(sub, panel, data);
    })
    .catch(function(err) {
      // [v2.0.9] The flight token guards the REJECTION path too
      // (the external review round's P1: the v2.0.8 guard covered
      // success only — a superseded flight's late error could wipe
      // the newer render and re-freeze the pane state).
      if (gen !== (panel._gen || 0)) return;
      panel._loading = false;
      panel.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
};

function renderValSubtab(sub, panel, data) {
  if (data._error) { panel.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>'; return; }
  // [v1.5] Fresh chart-config stash per render — indices used to keep
  // growing across re-renders of the same panel (stale configs leaked).
  panel._valChartCfgs = {};
  if (sub === 'fundamentals' || sub === 'multiples') { renderValGrouped(panel, data); return; }
  if (sub === 'all') { renderValAll(panel, data); return; }
  // overview / intrinsic → optional KPIs + generic sections
  // [v1.28.9] The ⚡ payload-cache provenance note (the financials look).
  // [v2.0.9] The 🛰️ payload freshness line (the roadmap's "inline data
  // freshness + gap indicators": source · last observation · last sync
  // · the missing-month warning — above the KPIs it describes).
  var html = '';
  if (data.freshness) {
    html += '<div class="fin-cache-note fin-freshness">' + esc(data.freshness) + '</div>';
  }
  if (data.cache_note) {
    html += '<div class="fin-cache-note"><span class="fin-cache-bolt">⚡</span> ' + esc(data.cache_note) + '</div>';
  }
  if (data.kpis && data.kpis.length) html += valKpisHtml(data.kpis);
  html += valSectionsHtml(data.sections || [], panel);
  panel.innerHTML = html || '<div class="loading">Sem dados</div>';
  mountValCharts(panel);
}

// ── [v1.24] Histórico tab — the company vs its OWN 5A history ─────────────
// 4 lazy subtabs (Visão Geral / Valuation 5A / Rentabilidade e Crescimento /
// Alavancagem e Risco) over the generic /sections/historical:<sub> endpoint.
// Flat payloads ({kpis?, sections}) — the SAME generic renderer as
// Valuation/Proventos/Opções (renderValSubtab: KPI cards + heatmap +
// side-by-side chart grids via fin-charts-grid + the collapsed tables).
window.loadHistSubtab = function(sub) {
  var panel = document.getElementById('tab-hist-' + sub);
  if (!panel || panel._loaded || panel._loading) return;
  var ticker = panel.getAttribute('data-ticker');
  if (!ticker) return;
  panel._loading = true;
  var gen = (panel._gen = (panel._gen || 0) + 1);   // [v2.0.8] this flight's token
  fetch('/api/webui/company/' + encodeURIComponent(ticker) +
        '/sections/historical:' + encodeURIComponent(sub) + '?_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(data) {
      panel._loading = false;
      // [v2.0.8] (a) a superseded request renders nothing — the
      // watchdog's Tentar novamente (or a newer load on the same
      // pane) bumps _gen and this flight's token went stale; (b) a
      // structured _error payload does NOT mark the pane loaded
      // (the old code set _loaded before rendering, so a failed
      // source kept the pane 'loaded' forever and the retry was
      // refused — the external review round's finding).
      if (gen !== (panel._gen || 0)) return;
      if (data && data._error) {
        panel.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>';
        return;
      }
      panel._loaded = true;
      renderValSubtab(sub, panel, data);
    })
    .catch(function(err) {
      // [v2.0.9] The flight token guards the REJECTION path too
      // (the external review round's P1: the v2.0.8 guard covered
      // success only — a superseded flight's late error could wipe
      // the newer render and re-freeze the pane state).
      if (gen !== (panel._gen || 0)) return;
      panel._loading = false;
      panel.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
};

// ── [v1.26] Governança tab (CGVN) — score/práticas ──────────────────────
// The Código de Melhores Práticas SELF-ASSESSMENT: how the company
// SAYS it is governed. Visão Geral is the GENERIC payload (/sections/
// governance:overview — KPIs + donut + chapter bars + score evolution);
// Práticas is a custom renderer (filter bar + expandable rows are
// interactive state — the proventos:historico precedent). The IPE
// events explorer is its OWN tab since v1.26 fix 1 (see the
// Informações Periódicas module below). All strings pass through esc().
var govPr = { ticker: '', dataRef: '', capitulo: '', adotada: '',
              q: '', timer: null };

window.loadGovSubtab = function(sub) {
  var panel = document.getElementById('tab-gov-' + sub);
  if (!panel || panel._loaded || panel._loading) return;
  var ticker = panel.getAttribute('data-ticker');
  if (!ticker) return;
  if (sub === 'overview') {
    panel._loading = true;
    var gen = (panel._gen = (panel._gen || 0) + 1);   // [v2.0.8] this flight's token
    fetch('/api/webui/company/' + encodeURIComponent(ticker) +
          '/sections/governance:overview?_t=' + Date.now())
      .then(function(r) { return r.json(); })
      .then(function(data) {
        panel._loading = false;
        // [v2.0.8] (a) a superseded request renders nothing — the
        // watchdog's Tentar novamente (or a newer load on the same
        // pane) bumps _gen and this flight's token went stale; (b) a
        // structured _error payload does NOT mark the pane loaded
        // (the old code set _loaded before rendering, so a failed
        // source kept the pane 'loaded' forever and the retry was
        // refused — the external review round's finding).
        if (gen !== (panel._gen || 0)) return;
        if (data && data._error) {
          panel.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>';
          return;
        }
        panel._loaded = true;
        renderValSubtab('overview', panel, data);
      })
      .catch(function(err) {
        // [v2.0.9] The flight token guards the REJECTION path too
        // (the external review round's P1: the v2.0.8 guard covered
        // success only — a superseded flight's late error could wipe
        // the newer render and re-freeze the pane state).
        if (gen !== (panel._gen || 0)) return;
        panel._loading = false;
        panel.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
      });
  } else if (sub === 'practices') {
    govPr.ticker = ticker;
    govPracticesLoad(panel);
  }
};

// .. Práticas (CGVN) — Exercício/Capítulo/Situação selects + busca .....
function govPracticesLoad(panel) {
  panel._loading = true;
  var gen = (panel._gen = (panel._gen || 0) + 1);   // [v2.0.8] this flight's token
  var url = '/api/webui/company/' + encodeURIComponent(govPr.ticker) +
    '/governance/practices?data_ref=' + encodeURIComponent(govPr.dataRef) +
    '&capitulo=' + encodeURIComponent(govPr.capitulo) +
    '&adotada=' + encodeURIComponent(govPr.adotada) +
    '&q=' + encodeURIComponent(govPr.q) + '&_t=' + Date.now();
  fetch(url)
    .then(function(r) { return r.json(); })
    .then(function(data) {
      panel._loading = false;
      if (gen !== (panel._gen || 0)) return;   // [v2.0.8] superseded flight
      if (data._error) {
        panel.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>';
        return;
      }
      panel._loaded = true;
      govPr.dataRef = data.data_referencia || '';
      renderGovPractices(panel, data);
    })
    .catch(function(err) {
      // [v2.0.9] The flight token guards the REJECTION path too
      // (the external review round's P1: the v2.0.8 guard covered
      // success only — a superseded flight's late error could wipe
      // the newer render and re-freeze the pane state).
      if (gen !== (panel._gen || 0)) return;
      panel._loading = false;
      panel.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
}

function _govAdotBadge(v) {
  var cls = { 'Sim': 'ok', 'Parcialmente': 'warn', 'Não': 'err',
              'Não se Aplica': 'na' }[v] || 'na';
  return '<span class="gov-badge gov-badge-' + cls + '">' + esc(v || '—') + '</span>';
}

function renderGovPractices(panel, data) {
  var filings = data.filings || [];
  var exSel = '<select class="gov-sel" data-govp="data_ref" aria-label="Exercício">';
  Array.prototype.forEach.call(filings, function(f) {
    var lbl = String(f.exercicio || f.data_referencia || '—') +
      ' — ' + _govPctBR(f.score_pct) + ' (' + f.sim + '/' + f.total + ')';
    var sel = (f.data_referencia === data.data_referencia) ? ' selected' : '';
    exSel += '<option value="' + esc(f.data_referencia) + '"' + sel + '>' +
             esc(lbl) + '</option>';
  });
  exSel += '</select>';
  var capSel = '<select class="gov-sel" data-govp="capitulo" aria-label="Capítulo">' +
    '<option value="">Todos os capítulos</option>';
  Array.prototype.forEach.call(data.capitulos || [], function(c) {
    capSel += '<option value="' + esc(c) + '"' +
      (c === data.filters.capitulo ? ' selected' : '') + '>' + esc(c) + '</option>';
  });
  capSel += '</select>';
  var adoSel = '<select class="gov-sel" data-govp="adotada" aria-label="Situação">' +
    '<option value="">Todas as situações</option>';
  Array.prototype.forEach.call(data.adotadas || [], function(a) {
    adoSel += '<option value="' + esc(a) + '"' +
      (a === data.filters.adotada ? ' selected' : '') + '>' + esc(a) + '</option>';
  });
  adoSel += '</select>';

  var linkHtml = data.link
    ? ' · <a class="gov-doc-link" href="' + esc(data.link) + '" target="_blank" rel="noopener">📄 protocolo na CVM</a>'
    : '';
  var h = '<div class="gov-card">' +
    '<div class="gov-pr-head">Exercício <strong>' + esc(String(data.exercicio || '—')) +
    '</strong> · entregue em ' + esc(fmtDate(data.data_entrega)) + linkHtml + '</div>' +
    '<div class="gov-filterbar">' +
    '<label class="gov-fl">Exercício ' + exSel + '</label>' +
    '<label class="gov-fl">Capítulo ' + capSel + '</label>' +
    '<label class="gov-fl">Situação ' + adoSel + '</label>' +
    '<label class="gov-fl gov-fl-grow">Busca <input type="search" class="gov-input" data-govp="q"' +
    ' placeholder="prática, explicação, item…" value="' + esc(data.filters.q || '') + '"></label>' +
    '<button type="button" class="gov-clear" data-govp-clear="1">Limpar</button>' +
    '</div></div>';

  var rows = data.rows || [];
  h += '<div class="val-section"><div class="reg-title">Práticas Recomendadas — ' +
    rows.length + ' linha(s)' +
    (data.filters.capitulo ? ' · ' + esc(data.filters.capitulo) : '') + '</div>';
  h += '<div class="gov-table-wrap"><table class="val-table gov-table"><thead><tr>' +
    '<th>Item</th><th>Capítulo</th><th>Prática Recomendada</th><th>Situação</th><th></th>' +
    '</tr></thead><tbody>';
  Array.prototype.forEach.call(rows, function(r, i) {
    h += '<tr class="gov-pr-row" data-govx="' + i + '">' +
      '<td class="gov-item">' + esc(r.id_item) + '</td>' +
      '<td class="gov-cap">' + esc(r.capitulo) + '</td>' +
      '<td class="gov-prat">' + esc(r.pratica) + '</td>' +
      '<td>' + _govAdotBadge(r.adotada) + '</td>' +
      '<td class="gov-chev">▸</td></tr>';
  });
  if (!rows.length) {
    h += '<tr><td colspan="5" class="gov-empty">Nenhuma prática para os filtros atuais.</td></tr>';
  }
  h += '</tbody></table></div>';
  // Expandable detail rows (Explicação texts are huge — click reveals).
  h += '<div class="gov-pr-details" style="display:none">';
  Array.prototype.forEach.call(rows, function(r, i) {
    h += '<div class="gov-pr-detail" data-govd="' + i + '">' +
      '<span class="gov-pr-det-k">Princípio</span> ' + esc(r.principio || '—') +
      '<br><span class="gov-pr-det-k">Explicação da companhia</span> ' +
      esc(r.explicacao || '— sem explicação declarada') + '</div>';
  });
  h += '</div></div>';
  panel.innerHTML = h;

  // wire: selects + busca (debounce) + limpar + expandable rows
  Array.prototype.forEach.call(panel.querySelectorAll('[data-govp]'), function(el) {
    if (el.tagName === 'SELECT') {
      el.onchange = function() {
        govPr[el.getAttribute('data-govp') === 'data_ref' ? 'dataRef'
                : el.getAttribute('data-govp')] = el.value;
        govPracticesLoad(panel);
      };
    } else {
      el.oninput = function() {
        clearTimeout(govPr.timer);
        govPr.timer = setTimeout(function() { govPr.q = el.value; govPracticesLoad(panel); }, 350);
      };
    }
  });
  var clearBtn = panel.querySelector('[data-govp-clear]');
  if (clearBtn) clearBtn.onclick = function() {
    govPr.capitulo = ''; govPr.adotada = ''; govPr.q = '';
    govPracticesLoad(panel);
  };
  panel._govToggle = panel._govToggle || function(ev) {
    var tr = ev.target && ev.target.closest ? ev.target.closest('tr.gov-pr-row') : null;
    if (!tr) return;
    var i = tr.getAttribute('data-govx');
    var det = panel.querySelector('.gov-pr-detail[data-govd="' + i + '"]');
    if (!det) return;
    var open = tr.classList.toggle('gov-open');
    det.style.display = open ? '' : 'none';
    var chev = tr.querySelector('.gov-chev');
    if (chev) chev.textContent = open ? '▾' : '▸';
  };
  panel.onclick = panel._govToggle;
}

// .. percent helper (pt-BR) — shared by the Governança renderers .....
function _govPctBR(v) {
  if (v === null || v === undefined || isNaN(v)) return '—';
  return Number(v * 100).toLocaleString('pt-BR',
    { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + '%';
}

// ── [v1.26 fix 1] Informações Periódicas tab (IPE) — faceted events ────
// SPLIT from Governança into its OWN tab (the user's verdict: "both
// provide info, but they are not supposed to be together, different
// purpose") — CGVN is the self-assessment, IPE is WHAT THE COMPANY
// FILED (AGO/AGE, avisos aos acionistas, fatos relevantes, calendário
// de eventos corporativos). No subtabs: initIpeTab() boots the ONE
// explorer pane (#tab-ipe-events) when the tab fragment lands
// (afterSettle — the initBacktestTab no-op-away-from-the-tab
// precedent). The .gov-* CSS classes are SHARED with Governança
// (same card/filterbar/chip look). The Ano select is CHRONOLOGICAL,
// newest first — server-side since v1.26 fix 1.
var ipeEv = { ticker: '', categoria: '', tipo: '', especie: '', ano: '',
              q: '', page: 1, pages: 1, timer: null };

window.initIpeTab = function() {
  var panel = document.getElementById('tab-ipe-events');
  if (!panel || panel._loaded || panel._loading) return;
  var ticker = panel.getAttribute('data-ticker');
  if (!ticker) return;
  ipeEv.ticker = ticker;
  ipeLoad(panel);
};

function _ipeFacetOptions(field, facets, current, emptyLabel) {
  var list = (facets && facets[field]) || [];
  var h = '';
  var has = {};
  Array.prototype.forEach.call(list, function(o) {
    var val = o.v === '' ? '__none__' : o.v;
    has[val] = true;
    var lbl = o.v === '' ? emptyLabel : o.v;
    h += '<option value="' + esc(val) + '"' +
      (val === current ? ' selected' : '') + '>' + esc(lbl) + ' (' + o.n + ')</option>';
  });
  // the current value may be absent from the narrowed facet list (a
  // combination with no co-occurrence) — keep it visible so the user
  // sees WHY the table is empty instead of a silently-reset select.
  if (current && !has[current]) {
    var curLbl = current === '__none__' ? emptyLabel : current;
    h = '<option value="' + esc(current) + '" selected>' + esc(curLbl) + ' (0)</option>' + h;
  }
  return h;
}

function ipeLoad(panel) {
  panel._loading = true;
  var gen = (panel._gen = (panel._gen || 0) + 1);   // [v2.0.8] this flight's token
  var url = '/api/webui/company/' + encodeURIComponent(ipeEv.ticker) +
    '/ipe/events?categoria=' + encodeURIComponent(ipeEv.categoria) +
    '&tipo=' + encodeURIComponent(ipeEv.tipo) +
    '&especie=' + encodeURIComponent(ipeEv.especie) +
    '&ano=' + encodeURIComponent(ipeEv.ano) +
    '&q=' + encodeURIComponent(ipeEv.q) +
    '&page=' + ipeEv.page + '&per_page=25&_t=' + Date.now();
  fetch(url)
    .then(function(r) { return r.json(); })
    .then(function(data) {
      panel._loading = false;
      if (gen !== (panel._gen || 0)) return;   // [v2.0.8] superseded flight
      if (data._error) {
        panel.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>';
        return;
      }
      panel._loaded = true;
      ipeEv.page = data.page || 1;
      ipeEv.pages = data.pages || 1;
      renderIpeEvents(panel, data);
    })
    .catch(function(err) {
      // [v2.0.9] The flight token guards the REJECTION path too
      // (the external review round's P1: the v2.0.8 guard covered
      // success only — a superseded flight's late error could wipe
      // the newer render and re-freeze the pane state).
      if (gen !== (panel._gen || 0)) return;
      panel._loading = false;
      panel.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
}

function ipeReset() {
  ipeEv.page = 1;
}

function renderIpeEvents(panel, data) {
  var f = data.filters || {};
  var facets = data.facets || {};

  // Quick chips — only values that exist for this ticker (data-driven,
  // no dead chips). Presence is checked against the chip's OWN field's
  // facet (Assembleias → categorias; AGO/AGE → tipos). Active = set.
  var chipHtml = '';
  var chipFacet = { categoria: 'categorias', tipo: 'tipos' };
  Array.prototype.forEach.call(data.chips || [], function(c) {
    var fl = (facets[chipFacet[c.field]] ) || [];
    var present = Array.prototype.some.call(fl, function(o) { return o.v === c.value; });
    if (!present) return;
    var active = f[c.field] === c.value;
    chipHtml += '<button type="button" class="gov-chip' + (active ? ' active' : '') +
      '" data-chip-field="' + esc(c.field) + '" data-chip-val="' + esc(c.value) +
      '" aria-pressed="' + (active ? 'true' : 'false') + '">' + esc(c.label) + '</button>';
  });

  var catSel = '<select class="gov-sel" data-ipef="categoria" aria-label="Categoria">' +
    '<option value="">Todas as categorias</option>' +
    _ipeFacetOptions('categorias', facets, f.categoria, '— sem categoria —') + '</select>';
  var tipSel = '<select class="gov-sel" data-ipef="tipo" aria-label="Tipo">' +
    '<option value="">Todos os tipos</option>' +
    _ipeFacetOptions('tipos', facets, f.tipo, '— sem tipo —') + '</select>';
  var espSel = '<select class="gov-sel" data-ipef="especie" aria-label="Espécie">' +
    '<option value="">Todas as espécies</option>' +
    _ipeFacetOptions('especies', facets, f.especie, '— sem espécie —') + '</select>';
  var anoSel = '<select class="gov-sel" data-ipef="ano" aria-label="Ano">' +
    '<option value="">Todos os anos</option>' +
    _ipeFacetOptions('anos', facets, f.ano, '—') + '</select>';

  var h = '<div class="gov-card">' +
    '<div class="gov-ev-head"><strong>' + esc(data.nome || ipeEv.ticker) + '</strong>' +
    ' · <span class="gov-ev-total">' + Number(data.total || 0).toLocaleString('pt-BR') +
    ' evento(s) com os filtros atuais</span>' +
    // [v2.1.13] mistral 4 — THE IPE FRESHNESS READ: "no new filings" and
    // "not synced for months" must NOT render identically — the newest
    // delivery's date + age rides the header.
    // [v2.1.13.1] openai P2 — the stamp reads the payload's UNFILTERED
    // latest_data_entrega (the company's own newest filing), not the
    // current filtered/paginated page's events (an older filter or page
    // 2 used to age it; an empty filter used to hide it).
    (function() {
      var last = String(data.latest_data_entrega || '').slice(0, 10);
      if (!last) {
        var evs = data.events || [];
        evs.forEach(function(e) {
          var d = String(e.data_entrega || '').slice(0, 10);
          if (d > last) last = d;
        });
      }
      if (!last) return '';
      var days = Math.floor((Date.now() - new Date(last + 'T12:00:00').getTime()) / 86400000);
      var age = days <= 0 ? 'hoje' : (days === 1 ? 'há 1 dia' : 'há ' + days + ' dias');
      if (days >= 60) age = 'há ' + Math.round(days / 30) + ' mês(es)';
      return ' · <span class="gov-ev-fresh muted">última entrega: ' +
        last.slice(8, 10) + '/' + last.slice(5, 7) + '/' + last.slice(0, 4) +
        ' (' + age + ')</span>';
    })() + '</div>';
  if (chipHtml) h += '<div class="gov-chips">' + chipHtml + '</div>';
  h += '<div class="gov-filterbar">' +
    '<label class="gov-fl">Categoria ' + catSel + '</label>' +
    '<label class="gov-fl">Tipo ' + tipSel + '</label>' +
    '<label class="gov-fl">Espécie ' + espSel + '</label>' +
    '<label class="gov-fl">Ano ' + anoSel + '</label>' +
    '<label class="gov-fl gov-fl-grow">Busca <input type="search" class="gov-input" data-ipef="q"' +
    ' placeholder="assunto…" value="' + esc(f.q || '') + '"></label>' +
    '<button type="button" class="gov-clear" data-ipef-clear="1">Limpar</button>' +
    '</div></div>';

  var evs = data.events || [];
  h += '<div class="val-section"><div class="reg-title">Eventos — Informações Periódicas e Eventuais (CVM)</div>';
  h += '<div class="gov-table-wrap"><table class="val-table gov-table gov-ev-table"><thead><tr>' +
    '<th>Data</th><th>Categoria</th><th>Tipo</th><th>Espécie</th><th>Assunto</th><th></th>' +
    '</tr></thead><tbody>';
  Array.prototype.forEach.call(evs, function(e) {
    var title = e.assunto || e.tipo || e.categoria || '—';
    var ver = (e.versao && e.versao > 1)
      ? ' <span class="gov-ver" title="Reapresentação">v' + esc(String(e.versao)) + '</span>' : '';
    h += '<tr>' +
      '<td class="gov-date">' + esc(fmtDate(e.data_entrega)) + ver + '</td>' +
      '<td class="gov-cat">' + esc(e.categoria || '—') + '</td>' +
      '<td class="gov-tip">' + esc(e.tipo || '—') + '</td>' +
      '<td class="gov-esp">' + esc(e.especie || '—') + '</td>' +
      '<td class="gov-assunto">' + esc(title) +
        (e.data_referencia && e.data_referencia !== e.data_entrega
          ? ' <span class="gov-ref">(ref. ' + esc(fmtDate(e.data_referencia)) + ')</span>' : '') +
      '</td>' +
      '<td>' + (e.link_download
        ? '<a class="gov-doc-link" href="' + esc(e.link_download) +
          '" target="_blank" rel="noopener" title="Abrir documento na CVM">📄</a>'
        : '—') + '</td></tr>';
  });
  if (!evs.length) {
    h += '<tr><td colspan="6" class="gov-empty">Nenhum evento para os filtros atuais.</td></tr>';
  }
  h += '</tbody></table></div>';
  // pager (the Carteira ledger pattern)
  if ((data.pages || 1) > 1) {
    h += '<div class="cart-pager">' +
      '<span class="cart-pager-info">' + Number(data.total || 0).toLocaleString('pt-BR') +
      ' evento(s)</span>' +
      '<button type="button" class="cart-btn cart-pager-btn" data-ipepg="prev"' +
      (data.page <= 1 ? ' disabled' : '') + '>◀</button>' +
      '<span class="cart-pager-page">' + data.page + ' / ' + data.pages + '</span>' +
      '<button type="button" class="cart-btn cart-pager-btn" data-ipepg="next"' +
      (data.page >= data.pages ? ' disabled' : '') + '>▶</button>' +
      '</div>';
  }
  h += '</div>';
  panel.innerHTML = h;

  // wire: facet selects (reset page), busca (debounce), limpar, chips, pager
  Array.prototype.forEach.call(panel.querySelectorAll('[data-ipef]'), function(el) {
    if (el.tagName === 'SELECT') {
      el.onchange = function() {
        ipeEv[el.getAttribute('data-ipef')] = el.value;
        ipeReset(); ipeLoad(panel);
      };
    } else {
      el.oninput = function() {
        clearTimeout(ipeEv.timer);
        ipeEv.timer = setTimeout(function() {
          ipeEv.q = el.value; ipeReset(); ipeLoad(panel);
        }, 350);
      };
    }
  });
  var evClear = panel.querySelector('[data-ipef-clear]');
  if (evClear) evClear.onclick = function() {
    ipeEv.categoria = ''; ipeEv.tipo = ''; ipeEv.especie = '';
    ipeEv.ano = ''; ipeEv.q = '';
    ipeReset(); ipeLoad(panel);
  };
  Array.prototype.forEach.call(panel.querySelectorAll('[data-chip-field]'), function(ch) {
    ch.onclick = function() {
      var fld = ch.getAttribute('data-chip-field');
      var val = ch.getAttribute('data-chip-val');
      ipeEv[fld] = (ipeEv[fld] === val) ? '' : val;   // toggle
      ipeReset(); ipeLoad(panel);
    };
  });
  Array.prototype.forEach.call(panel.querySelectorAll('[data-ipepg]'), function(btn) {
    btn.onclick = function() {
      var d = btn.getAttribute('data-ipepg') === 'next' ? 1 : -1;
      ipeEv.page = Math.min(Math.max(1, ipeEv.page + d), ipeEv.pages);
      ipeLoad(panel);
    };
  });
}

// ── [v1.25] Backtest — the interactive simulator. [v1.28.1] a FERRAMENTAS
// tool (moved from the company tab — the user's ask: "lets move backtest
// from companies to tools, to be with the other interactive tools we
// added — you will have do adapt to search for ticker"). The static
// PETR4_backtest_dashboard.html was ONE frozen scenario per HTML file
// (fixed thresholds, no costs, no stops, no comparison). This module is
// the interactive rebirth: a TICKER PICKER (the screener's single-
// selection pattern, ?b=PETR4 deep link) opens a parameter form fed by
// /backtest/meta (every strategy ships its own threshold specs), runs
// via POST /backtest/run, renders KPIs + equity × buy&hold + drawdown +
// price-with-trade-markers + the trade log, and keeps a PINNED SCENARIO
// list (localStorage, per ticker) with a comparison table + overlaid
// equity curves — the "different scenarios" the static report could
// never do. All server strings pass through esc(); charts are destroyed
// via canvas._chart (destroyChartsIn covers every re-render).
//
// [v1.28.1] polish: chart axes + tooltips in dd/mm/aaaa (the BR
// standard — they were aaaa-mm-dd), the trade log's headers aligned
// with the data columns (th-num over the right-aligned .val-val cells),
// two new KPI cards (Retorno Médio/Trade + Tempo Médio Posição — the
// payload already carried them, the grid never showed them) and a
// proper loading card while /backtest/meta opens a ticker.
var btState = { meta: null, ticker: '', result: null, running: false,
                activeIdx: -1 };

// scenario pin colors (fixed roster — the overlay legend stays readable)
var BT_SCEN_COLORS = ['#0d9488', '#2563eb', '#d97706', '#7c3aed', '#dc2626',
                      '#0891b2', '#65a30d', '#db2777'];
var BT_SCEN_MAX = 8;

function _btPct(v, dec) {
  if (v === null || v === undefined || isNaN(v)) return '—';
  return Number(v).toLocaleString('pt-BR',
    { minimumFractionDigits: dec === undefined ? 2 : dec,
      maximumFractionDigits: dec === undefined ? 2 : dec }) + '%';
}
function _btNum(v, dec) {
  if (v === null || v === undefined || isNaN(v)) return '—';
  return Number(v).toLocaleString('pt-BR',
    { minimumFractionDigits: dec || 0, maximumFractionDigits: dec || 0 });
}
function _btSignClass(v) { return v > 0 ? 'pos' : (v < 0 ? 'neg' : 'neu'); }

// [v1.28.1] ISO aaaa-mm-dd → dd/mm/aaaa for the chart axes/tooltips
// (fmtDate passes anything that isn't a full ISO date through — the
// downsampled labels are always full dates, so this is exact).
function _btDateFmt(v) { return fmtDate(String(v)); }

// [v1.28.1] Shared x-axis + tooltip config for every backtest chart —
// the BR date format on the ticks AND the tooltip title.
function _btDateScale(maxTicks) {
  return { grid: { color: chartTheme().grid },
           ticks: { color: chartTheme().text, maxTicksLimit: maxTicks || 10,
                    callback: function(v) {
                      return _btDateFmt(this.getLabelForValue(v));
                    } } };
}
function _btDateTooltip() {
  return { callbacks: { title: function(items) {
            return items && items[0] ? _btDateFmt(items[0].label) : '';
          } } };
}
// date-formatted tooltip + a custom label callback (the money lines)
function _btDateTooltipLabel(labelFn) {
  var tip = _btDateTooltip();
  tip.callbacks.label = labelFn;
  return tip;
}

// ── the picker (the screener's single-ticker pattern, its own ids) ──

window.btToolFocusPicker = function() {
  var el = document.getElementById('bt-tool-search');
  if (el) el.focus();
};

function initBacktestTool() {
  var input = document.getElementById('bt-tool-search');
  var drop = document.getElementById('bt-tool-dropdown');
  // [WebUI 2.0] element-scoped guard (was btState.toolBooted — same
  // revisit fix as initToolsPage/initScreener; the running backtest's
  // state survives the tab navigation).
  if (!input || !drop || input._booted) return;
  input._booted = true;

  // Deep link: ?b=PETR4 — opens the simulator and switches the family
  // pill (same as the screener's ?s= boot).
  var bootTk = '';
  try {
    bootTk = (new URLSearchParams(window.location.search).get('b') || '')
      .trim().toUpperCase();
  } catch (e) { /* noop */ }
  if (/^[A-Z0-9]{4,6}$/.test(bootTk)) {
    btState.ticker = bootTk;
    try {
      var pill = document.getElementById('family-pill-backtest');
      if (pill) pill.click();
    } catch (e) { /* noop */ }
  }

  var debounce = null;
  input.addEventListener('input', function() {
    clearTimeout(debounce);
    // [v2.0.13] Abort the in-flight search FIRST (openai 2.1): the
    // v2.0.12 abort only fired inside *DropSearch — i.e. only when a
    // NEW search started. Clearing the input hid the dropdown but let
    // the old response land and RE-OPEN it with stale results; typing
    // through the 250ms window left the earlier request racing the
    // newer one. Killing it here covers both (an aborted request's
    // AbortError is swallowed inside the search — only real errors
    // hide the dropdown).
    if (drop._searchAbort) { try { drop._searchAbort.abort(); } catch (e) {} }
    var q = input.value.trim();
    if (!q) { btToolDropHide(drop); return; }
    debounce = setTimeout(function() { btToolDropSearch(drop, q); }, 250);
  });
  input.addEventListener('keydown', function(ev) {
    var items = drop._items || [];
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
      if (!items.length) return;
      ev.preventDefault();
      btState.activeIdx = ev.key === 'ArrowDown'
        ? Math.min(btState.activeIdx + 1, items.length - 1)
        : Math.max(btState.activeIdx - 1, 0);
      btToolDropRender(drop);
    } else if (ev.key === 'Enter') {
      ev.preventDefault();
      var tk = (btState.activeIdx >= 0 && items[btState.activeIdx])
        ? items[btState.activeIdx].ticker
        : input.value.trim().toUpperCase();
      if (tk) { btToolSetTicker(tk); input.value = ''; btToolDropHide(drop); }
    } else if (ev.key === 'Escape') {
      btToolDropHide(drop);
    }
  });
  // Click outside closes the dropdown — ONE listener per process
  // ([WebUI 2.0] fresh query per click, the cmp/scr convention).
  if (!window._btDocClickWired) {
    window._btDocClickWired = true;
    document.addEventListener('click', function(ev) {
      var d = document.getElementById('bt-tool-dropdown');
      if (d && !d.hidden && d.parentNode && !d.parentNode.contains(ev.target)) {
        btToolDropHide(d);
      }
    });
  }

  if (btState.ticker) btToolOpen(); else btToolShowEmpty();
}

function btToolDropSearch(drop, q) {
  // [v2.0.12] same abort guard as the comparison/screener pickers
  // (qwen's roadmap item) — the third picker gets it too.
  if (drop._searchAbort) { try { drop._searchAbort.abort(); } catch (e) {} }
  drop._searchAbort = (typeof AbortController !== 'undefined')
    ? new AbortController() : null;
  fetch('/api/webui/tools/comparison/search?q=' + encodeURIComponent(q),
        drop._searchAbort ? { signal: drop._searchAbort.signal } : {})
    .then(function(r) { return r.json(); })
    .then(function(d) {
      var items = (d && d.results) || [];
      if (!items.length) {
        drop._items = null; btState.activeIdx = -1;
        drop.hidden = true;
        return;
      }
      drop._items = items;
      btState.activeIdx = -1;
      btToolDropRender(drop);
    })
    .catch(function(err) {
      if (err && err.name === 'AbortError') return;
      btToolDropHide(drop);
    });
}

function btToolDropRender(drop) {
  var items = drop._items || [];
  var current = btState.ticker;
  var html = '';
  items.forEach(function(it, i) {
    var isCur = it.ticker === current;
    html += '<button type="button" class="cmp-drop-item' +
      (i === btState.activeIdx ? ' active' : '') + (isCur ? ' added' : '') +
      '" data-tk="' + esc(it.ticker) + '">' +
      '<span class="cmp-drop-tk">' + esc(it.ticker) + '</span>' +
      '<span class="cmp-drop-name">' + esc(it.name || '') + '</span>' +
      (isCur ? '<span class="cmp-drop-added">no backtest</span>' : '') +
      '</button>';
  });
  drop.innerHTML = html;
  drop.hidden = false;
  Array.prototype.forEach.call(drop.querySelectorAll('.cmp-drop-item'), function(btn) {
    btn.addEventListener('click', function() {
      var input = document.getElementById('bt-tool-search');
      btToolSetTicker(btn.getAttribute('data-tk') || '');
      if (input) input.value = '';
      btToolDropHide(drop);
    });
  });
}

function btToolDropHide(drop) {
  drop.hidden = true;
  drop._items = null;
  btState.activeIdx = -1;
}

function btToolSetTicker(tk) {
  tk = String(tk || '').trim().toUpperCase();
  // Same B3 shape the server validates — anything from the dropdown or
  // free typing must match before it reaches the API.
  if (!/^[A-Z0-9]{4,6}$/.test(tk) || tk === btState.ticker) return;
  btState.ticker = tk;
  btToolSyncUrl();
  btToolOpen();
}

function btToolSyncUrl() {
  // Only THIS tool's ?b= key is rewritten — the comparison's ?t= and
  // the screener's ?s= deep links survive alongside.
  try {
    var url = new URL(window.location.href);
    if (btState.ticker) {
      url.searchParams.set('b', btState.ticker);
    } else {
      url.searchParams.delete('b');
    }
    // [v2.0.7] keep the current entry's history STATE (the tools used to
    // wipe it to '' — the deep-nav popstate marker died on every picker
    // change and back/forward fell to the dead path).
    window.history.replaceState(history.state, '', url.pathname + url.search);
  } catch (e) { /* noop */ }
}

window.btToolClear = function() {
  btState.ticker = '';
  btState.meta = null;
  btState.result = null;
  // [v1.28.4] clearing also kills any run in flight (the btToolOpen
  // rule — a late answer has no pane to land on anyway, but the fetch
  // socket and the running flag deserve the clean death).
  btRunSeq++;
  if (btRunAbort) { try { btRunAbort.abort(); } catch (e) { /* noop */ } btRunAbort = null; }
  btState.running = false;
  btToolSyncUrl();
  btToolShowEmpty();
  btToolFocusPicker();
};

function btToolShowEmpty() {
  var box = document.getElementById('bt-tool-result');
  if (!box) return;
  destroyChartsIn(box);
  box.innerHTML =
    '<div class="cmp-empty">' +
    '<div class="cmp-empty-icon">⏪</div>' +
    '<p class="cmp-empty-title">Escolha um ticker para simular</p>' +
    '<p class="cmp-empty-hint">Informe o ticker acima. O backtest roda ' +
    '8 estratégias (valor, qualidade, renda, composta, cruzamento de ' +
    'médias e buy &amp; hold) com parâmetros livres — período, capital, ' +
    '% de posição, dias máximos, stop, take e corretagem — e fixa ' +
    'cenários lado a lado para comparar.</p></div>';
}

// open ONE ticker: loading card → /backtest/meta → the full shell
// [v1.28.2] + the stale-response guard (the cmpLoad/scrLoad rule): the
// meta build for ticker A must never overwrite the shell of ticker B.
// [v1.28.4] + CANCELAR (the screener's pattern on the tool's two loads
// — this one and the run): the loading card carries the button and the
// fetch rides an AbortController; the pane rests on a cancel message
// while the server keeps computing (a cached meta answers instantly on
// the retry).
var btToolReqSeq = 0;
var btToolAbort = null;

function btToolOpen() {
  var box = document.getElementById('bt-tool-result');
  if (!box || !btState.ticker) return;
  var seq = ++btToolReqSeq;
  if (btToolAbort) { try { btToolAbort.abort(); } catch (e) { /* noop */ } }
  var ac = (typeof AbortController !== 'undefined') ? new AbortController() : null;
  btToolAbort = ac;
  // [v1.28.4] a ticker switch ALSO kills any run in flight — its late
  // answer must never land in the new ticker's result box (the seq
  // bump makes the aborted fetch's handlers stay quiet).
  btRunSeq++;
  if (btRunAbort) { try { btRunAbort.abort(); } catch (e) { /* noop */ } btRunAbort = null; }
  btState.running = false;
  destroyChartsIn(box);
  btState.meta = null;
  btState.result = null;
  box.innerHTML = toolLoadingHtml('bt-load',
    'Abrindo o backtest de ' + esc(btState.ticker),
    'Carregando as estratégias e o histórico de preços do ticker…',
    'btToolCancel()');
  toolLoadingStart('bt-load');
  fetch('/api/webui/company/' + encodeURIComponent(btState.ticker) +
        '/backtest/meta?_t=' + Date.now(), ac ? { signal: ac.signal } : undefined)
    .then(function(r) { return r.json(); })
    .then(function(meta) {
      if (seq !== btToolReqSeq) return;  // superseded — a newer ticker owns the pane
      if (btToolAbort === ac) btToolAbort = null;
      toolLoadingStop('bt-load');
      if (meta._error) {
        box.innerHTML = '<div class="error">Erro: ' + esc(meta._error) + '</div>' +
          '<p class="scr-back"><button type="button" class="cmp-range-btn" ' +
          'onclick="btToolClear()">← escolher outro ticker</button></p>';
        return;
      }
      btState.meta = meta;
      _btRenderShell();
    })
    .catch(function(err) {
      if (seq !== btToolReqSeq) return;  // superseded — stay quiet
      if (btToolAbort === ac) btToolAbort = null;
      toolLoadingStop('bt-load');
      if (ac && err && err.name === 'AbortError') return;  // Cancelar owns the UI
      box.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>' +
        '<p class="scr-back"><button type="button" class="cmp-range-btn" ' +
        'onclick="btToolClear()">← escolher outro ticker</button></p>';
    });
}

// [v1.28.4] Cancelar on the meta load — kills the WAIT, not the work
// (the scrCancel rule): the pane rests on a cancel message with both
// ways out (retry / another ticker).
window.btToolCancel = function() {
  btToolReqSeq++;  // the in-flight answer, if any, is stale from this moment
  if (btToolAbort) { try { btToolAbort.abort(); } catch (e) { /* noop */ } btToolAbort = null; }
  toolLoadingStop('bt-load');
  var box = document.getElementById('bt-tool-result');
  if (!box) return;
  destroyChartsIn(box);
  box.innerHTML =
    '<div class="cmp-empty">' +
    '<p class="cmp-empty-title">Abertura cancelada.</p>' +
    '<p class="cmp-empty-hint">O carregamento do backtest de ' +
    esc(btState.ticker) + ' foi interrompido — tentar de novo é imediato ' +
    '(o que já foi calculado fica em cache).</p>' +
    '<p class="scr-back"><button type="button" class="cmp-range-btn" ' +
    'onclick="btToolRetry()">abrir ' + esc(btState.ticker) + ' novamente</button> ' +
    '<button type="button" class="cmp-range-btn" ' +
    'onclick="btToolClear()">← escolher outro ticker</button></p></div>';
};

window.btToolRetry = function() { btToolOpen(); };

function _btRenderShell() {
  // [v1.28.1] The shell renders INSIDE the tool's result box — the
  // company tab's #bt-root partial is gone; the picker above owns the
  // ticker now. Everything below (#bt-result, #bt-scenarios, the form
  // inputs) keeps its v1.25 ids — btRun/btPinScenario/… unchanged.
  var box = document.getElementById('bt-tool-result');
  if (!box) return;
  var m = btState.meta;
  var d = m.defaults || {};
  var html = '<div class="tab-backtest" id="bt-root">';

  // ── 0. the ticker context row (the picker is above; this anchors
  //    WHAT is being simulated, with a jump into the company page) ──
  html += '<div class="bt-tickerbar">' +
    '<div class="bt-ticker-main"><span class="bt-ticker-label">Simulando</span>' +
    '<span class="bt-ticker-tk">' + esc(btState.ticker) + '</span>' +
    (m.range ? '<span class="bt-ticker-range">' + esc(fmtDate(m.range.first)) +
     ' → ' + esc(fmtDate(m.range.last)) + '</span>' : '') +
    '</div>' +
    '<div class="bt-ticker-actions">' +
    '<a class="cmp-range-btn" href="/webui/company/' + encodeURIComponent(btState.ticker) +
    '" title="Abrir a página da empresa">abrir empresa ↗</a>' +
    '<button type="button" class="cmp-range-btn" title="Escolher outro ticker"' +
    ' onclick="btToolClear()">trocar ticker</button>' +
    '</div></div>';

  // ── 1. Parâmetros ──
  html += '<div class="bt-card bt-form-card">';
  html += '<div class="bt-card-title">Parâmetros</div>';
  html += '<div class="bt-form">';
  // strategy + period row
  html += '<div class="bt-field"><span>Estratégia</span>' +
    '<select id="bt-strategy" class="bt-select" onchange="btStrategyChange()">';
  (m.strategies || []).forEach(function(s) {
    html += '<option value="' + esc(s.name) + '">' + esc(s.label) + '</option>';
  });
  html += '</select><div class="bt-field-note" id="bt-strategy-desc"></div></div>';
  // period presets + dates
  html += '<div class="bt-field"><span>Período</span>' +
    '<div class="bt-presets" id="bt-presets">';
  (m.presets || []).forEach(function(p, i) {
    html += '<button type="button" class="bt-preset-btn' +
      (p.label === '3A' ? ' active' : '') + '" data-start="' + esc(p.start) +
      '" data-end="' + esc(p.end) + '" onclick="btPreset(this)">' + esc(p.label) + '</button>';
  });
  html += '</div><div class="bt-dates">' +
    '<input type="date" id="bt-start" value="' + esc(d.start_date || '') + '">' +
    '<span class="bt-dates-sep">→</span>' +
    '<input type="date" id="bt-end" value="' + esc(d.end_date || '') + '">' +
    '</div></div>';
  // engine params
  html += '<div class="bt-params-grid">';
  html += '<div class="bt-field"><span>Capital inicial (R$)</span>' +
    '<input type="number" id="bt-capital" min="100" step="500" value="' +
    esc(String(d.initial_capital || 10000)) + '"></div>';
  html += '<div class="bt-field"><span>% do capital por entrada</span>' +
    '<input type="number" id="bt-position" min="5" max="100" step="5" value="' +
    esc(String(d.position_pct || 100)) + '"></div>';
  html += '<div class="bt-field" id="bt-field-mh"><span>Dias máx. de posição (0 = sem limite)</span>' +
    '<input type="number" id="bt-maxhold" min="0" max="2520" step="21" value="' +
    esc(String(d.max_holding_days || 0)) + '"></div>';
  html += '<div class="bt-field" id="bt-field-st"><span>Stop-loss % (0 = desligado)</span>' +
    '<input type="number" id="bt-stop" min="0" max="95" step="1" value="0"></div>';
  html += '<div class="bt-field" id="bt-field-tp"><span>Take-profit % (0 = desligado)</span>' +
    '<input type="number" id="bt-take" min="0" max="1000" step="5" value="0"></div>';
  html += '<div class="bt-field"><span>Corretagem por operação (R$)</span>' +
    '<input type="number" id="bt-fee" min="0" step="1" value="0"></div>';
  html += '</div>'; // bt-params-grid
  // dynamic thresholds + exit toggle
  // [v1.28.5] The ENTRY group sits above the toggle; the "Saída por
  // sinal" group renders BELOW the checkbox and only exists on
  // screen while the toggle is ON (the old form drew the exit
  // thresholds ABOVE the unchecked box — "usa os limiares de saída
  // abaixo" pointed at nothing, and the fields sat there inert).
  html += '<div id="bt-thresholds"></div>';
  html += '<div class="bt-exit-row" id="bt-exit-row">' +
    '<label class="bt-check"><input type="checkbox" id="bt-exitsignal"' +
    ' onchange="btExitToggle()">' +
    ' Sair quando o sinal reverter (usa os limiares de saída abaixo)</label></div>';
  html += '<div id="bt-exit-thresholds"></div>';
  // run button + notes
  html += '<div class="bt-actions"><button type="button" class="bt-run-btn" id="bt-run-btn" onclick="btRun()">▶ Executar backtest</button></div>';
  html += '<div class="bt-note">Decisões no fechamento do pregão (sem look-ahead intradiário); ' +
    'stop/take verificados no fechamento diário; proventos não são reinvestidos; ' +
    'Sharpe com taxa livre de risco = 0. Preços do COTAHIST (lote padrão).</div>';
  html += '</div></div>'; // bt-form / card

  // ── 2. Resultado ──
  html += '<div id="bt-result"><div class="bt-empty">Configure os parâmetros e execute para ver o resultado.</div></div>';

  // ── 3. Cenários ──
  html += '<div id="bt-scenarios"></div>';

  html += '</div>';  // .tab-backtest#bt-root
  box.innerHTML = html;
  btStrategyChange();          // primes thresholds + kind-specific visibility
  _btRenderScenarios();
}

// strategy change → thresholds + which engine fields apply
window.btStrategyChange = function() {
  var sel = document.getElementById('bt-strategy');
  if (!sel || !btState.meta) return;
  var spec = null;
  (btState.meta.strategies || []).forEach(function(s) {
    if (s.name === sel.value) spec = s;
  });
  if (!spec) return;
  var d = spec.defaults || {};
  var desc = document.getElementById('bt-strategy-desc');
  if (desc) desc.textContent = spec.description || '';
  var mh = document.getElementById('bt-maxhold');
  if (mh) mh.value = d.max_holding_days !== undefined ? d.max_holding_days : 252;
  var es = document.getElementById('bt-exitsignal');
  if (es) es.checked = !!d.exit_on_signal;

  // [v1.28.5] thresholds split in two groups: ENTRADA above the
  // toggle, SAÍDA POR SINAL below it — the exit fields obey the
  // checkbox (nothing below it while unchecked; the run ignores
  // them too, exit_on_signal=false gates the engine).
  var box = document.getElementById('bt-thresholds');
  var xbox = document.getElementById('bt-exit-thresholds');
  var html = '';
  function condField(c) {
    return '<div class="bt-field"><span>' + esc(c.label) + '</span>' +
      '<input type="number" id="bt-th-' + esc(c.key) + '" min="' + esc(String(c.min)) +
      '" max="' + esc(String(c.max)) + '" step="' + esc(String(c.step)) +
      '" value="' + esc(String(c.default)) + '"></div>';
  }
  if ((spec.entry || []).length) {
    html += '<div class="bt-th-group"><div class="bt-th-title">Entrada</div>' +
      '<div class="bt-params-grid">' + spec.entry.map(condField).join('') + '</div></div>';
  }
  if (box) box.innerHTML = html;
  var xhtml = '';
  if ((spec.exit || []).length) {
    xhtml += '<div class="bt-th-group"><div class="bt-th-title">Saída por sinal</div>' +
      '<div class="bt-params-grid">' + spec.exit.map(condField).join('') + '</div></div>';
  }
  if (xbox) xbox.innerHTML = xhtml;

  // kind-specific visibility: buy_hold ignores stops/holding/exit-signal;
  // ma_cross exits by the cross itself (no exit thresholds)
  var isBh = spec.kind === 'buy_hold';
  ['bt-field-mh', 'bt-field-st', 'bt-field-tp'].forEach(function(id) {
    var el = document.getElementById(id);
    if (el) el.style.display = isBh ? 'none' : '';
  });
  var xr = document.getElementById('bt-exit-row');
  var hasExitConds = spec.kind === 'fundamental' && (spec.exit || []).length > 0;
  if (xr) xr.style.display = hasExitConds ? '' : 'none';
  btExitToggle();
};

// [v1.28.5] The exit-threshold group obeys its toggle: checked → the
// "Saída por sinal" fields appear right below the checkbox; unchecked
// → hidden (they carry no effect — the engine only reads the exit
// conditions when exit_on_signal is on).
window.btExitToggle = function() {
  var es = document.getElementById('bt-exitsignal');
  var xbox = document.getElementById('bt-exit-thresholds');
  if (!xbox) return;
  xbox.style.display = (es && es.checked) ? '' : 'none';
};

window.btPreset = function(btn) {
  var s = document.getElementById('bt-start');
  var e = document.getElementById('bt-end');
  if (!s || !e) return;
  s.value = btn.getAttribute('data-start');
  e.value = btn.getAttribute('data-end');
  Array.prototype.forEach.call(btn.parentNode.querySelectorAll('.bt-preset-btn'), function(b) {
    b.classList.toggle('active', b === btn);
  });
};

// collect the form → params object (numbers coerced; absent thresholds skipped)
function _btCollect() {
  var val = function(id) {
    var el = document.getElementById(id);
    return el ? el.value : '';
  };
  var num = function(id) {
    var v = parseFloat(val(id));
    return isNaN(v) ? null : v;
  };
  var spec = null;
  (btState.meta.strategies || []).forEach(function(s) {
    if (s.name === val('bt-strategy')) spec = s;
  });
  var p = {
    strategy: val('bt-strategy'),
    start_date: val('bt-start'),
    end_date: val('bt-end'),
    initial_capital: num('bt-capital'),
    position_pct: num('bt-position'),
    max_holding_days: num('bt-maxhold') || 0,
    stop_loss_pct: num('bt-stop') || 0,
    take_profit_pct: num('bt-take') || 0,
    fee_brl: num('bt-fee') || 0,
    exit_on_signal: false,
    thresholds: {}
  };
  if (spec) {
    (spec.entry || []).concat(spec.exit || []).forEach(function(c) {
      var v = num('bt-th-' + c.key);
      if (v !== null) p.thresholds[c.key] = v;
    });
    if (spec.kind === 'fundamental') {
      var es = document.getElementById('bt-exitsignal');
      p.exit_on_signal = !!(es && es.checked);
    }
  }
  return p;
}

// [v1.28.4] CANCELAR on the RUN — the last load that lacked it: a
// full-range simulation grinds pregão a pregão for a while; the run
// rides the shared loading card (spinner + elapsed + Cancelar) and an
// AbortController. The seq ticket guards the button-state handoffs
// (cancel → retry while the aborted fetch is still rejecting).
var btRunSeq = 0;
var btRunAbort = null;

window.btRun = function() {
  var root = document.getElementById('bt-root');
  var box = document.getElementById('bt-result');
  if (!root || !box || btState.running) return;
  var params = _btCollect();
  var seq = ++btRunSeq;
  if (btRunAbort) { try { btRunAbort.abort(); } catch (e) { /* noop */ } }
  var ac = (typeof AbortController !== 'undefined') ? new AbortController() : null;
  btRunAbort = ac;
  btState.running = true;
  var btn = document.getElementById('bt-run-btn');
  if (btn) { btn.disabled = true; btn.textContent = '⏳ Executando…'; }
  box.innerHTML = toolLoadingHtml('bt-run-load',
    'Rodando o backtest de ' + esc(btState.ticker),
    'A simulação percorre os pregões do período no servidor — cancelar ' +
    'interrompe a espera, não a simulação (os parâmetros ficam aí).',
    'btCancelRun()');
  toolLoadingStart('bt-run-load');
  var init = { method: 'POST',
               headers: { 'Content-Type': 'application/json' },
               body: JSON.stringify(params) };
  if (ac) init.signal = ac.signal;
  fetch('/api/webui/company/' + encodeURIComponent(btState.ticker) + '/backtest/run', init)
    .then(function(r) { return r.json(); })
    .then(function(data) {
      if (seq !== btRunSeq) return;  // superseded / canceled
      if (btRunAbort === ac) btRunAbort = null;
      btState.running = false;
      toolLoadingStop('bt-run-load');
      if (btn) { btn.disabled = false; btn.textContent = '▶ Executar backtest'; }
      if (data._error) {
        box.innerHTML = '<div class="bt-card"><div class="error">Erro: ' +
          esc(data._error) + '</div></div>';
        return;
      }
      btState.result = data;
      _btRenderResult(data);
    })
    .catch(function(err) {
      if (seq !== btRunSeq) return;  // superseded / canceled — stay quiet
      if (btRunAbort === ac) btRunAbort = null;
      btState.running = false;
      toolLoadingStop('bt-run-load');
      if (btn) { btn.disabled = false; btn.textContent = '▶ Executar backtest'; }
      if (ac && err && err.name === 'AbortError') return;  // Cancelar owns the UI
      box.innerHTML = '<div class="bt-card"><div class="error">Erro: ' +
        esc(err.message) + '</div></div>';
    });
};

// [v1.28.4] Cancelar on the run — the button comes back, the pane
// rests on a cancel message, the Parâmetros card above is untouched
// (one click from running it again — maybe with a shorter período).
window.btCancelRun = function() {
  btRunSeq++;  // the in-flight answer, if any, is stale from this moment
  if (btRunAbort) { try { btRunAbort.abort(); } catch (e) { /* noop */ } btRunAbort = null; }
  btState.running = false;
  var btn = document.getElementById('bt-run-btn');
  if (btn) { btn.disabled = false; btn.textContent = '▶ Executar backtest'; }
  toolLoadingStop('bt-run-load');
  var box = document.getElementById('bt-result');
  if (!box) return;
  destroyChartsIn(box);
  box.innerHTML =
    '<div class="cmp-empty">' +
    '<p class="cmp-empty-title">Backtest cancelado.</p>' +
    '<p class="cmp-empty-hint">A espera foi interrompida. Os parâmetros ' +
    'continuam configurados no cartão acima — execute de novo, ou encurte ' +
    'o período antes.</p>' +
    '<p class="scr-back"><button type="button" class="cmp-range-btn" ' +
    'onclick="btRunRetry()">▶ executar novamente</button></p></div>';
};

window.btRunRetry = function() { btRun(); };

// compact one-line scenario summary (labels come from the meta specs)
function _btParamSummary(p) {
  var spec = null;
  (btState.meta.strategies || []).forEach(function(s) {
    if (s.name === p.strategy) spec = s;
  });
  var bits = [];
  if (spec) {
    (spec.entry || []).forEach(function(c) {
      var v = p.thresholds[c.key];
      if (v !== undefined)
        bits.push(c.label.replace(/ de entrada/, '') + ' ' +
          _btNum(v, String(v).indexOf('.') >= 0 ? 1 : 0) + (c.suffix || ''));
    });
  }
  if (p.position_pct && p.position_pct < 100) bits.push(_btNum(p.position_pct) + '% do capital');
  if (p.max_holding_days > 0) bits.push('máx ' + _btNum(p.max_holding_days) + 'd');
  if (p.stop_loss_pct > 0) bits.push('stop ' + _btNum(p.stop_loss_pct) + '%');
  if (p.take_profit_pct > 0) bits.push('take ' + _btNum(p.take_profit_pct) + '%');
  if (p.fee_brl > 0) bits.push('taxa R$ ' + _btNum(p.fee_brl, 2));
  return bits.join(' · ') || 'padrões da estratégia';
}

function _btRenderResult(r) {
  var box = document.getElementById('bt-result');
  if (!box) return;
  var perf = r.performance || {};
  var html = '<div class="bt-card">';
  html += '<div class="bt-card-title-row"><div class="bt-card-title">Resultado — ' +
    esc(r.label) + '</div>' +
    '<button type="button" class="bt-pin-btn" onclick="btPinScenario()">📌 Fixar cenário</button></div>';
  html += '<div class="bt-sub">' + esc(_btParamSummary(r.params)) + ' · ' +
    esc(fmtDate(r.period.start)) + ' → ' + esc(fmtDate(r.period.end)) +
    ' · ' + _btNum(r.period.bars) + ' pregões</div>';

  // warnings
  (r.warnings || []).forEach(function(w) {
    html += '<div class="bt-warn">⚠ ' + esc(w) + '</div>';
  });

  // KPI grid — [v1.28.1] + Retorno Médio/Trade and Tempo Médio de
  // Posição (the payload always carried them; the grid never showed
  // them — "you can improve if possible").
  var kpis = [
    { label: 'Retorno Total', value: _btPct(perf.total_return_pct), cls: _btSignClass(perf.total_return_pct) },
    { label: 'CAGR', value: _btPct(perf.cagr_pct), cls: _btSignClass(perf.cagr_pct) },
    { label: 'Max Drawdown', value: '−' + _btPct(perf.max_drawdown_pct), cls: 'neg' },
    { label: 'Sharpe', value: _btNum(perf.sharpe_ratio, 2), cls: perf.sharpe_ratio >= 1 ? 'pos' : 'neu' },
    { label: 'Win Rate', value: _btPct(perf.win_rate_pct, 1), cls: _btSignClass(perf.win_rate_pct - 50) },
    { label: 'Alpha vs B&H', value: _btPct(perf.alpha_vs_buy_hold), cls: _btSignClass(perf.alpha_vs_buy_hold) },
    { label: 'Fator de Lucro', value: perf.profit_factor === null ? '∞' : _btNum(perf.profit_factor, 2), cls: perf.profit_factor >= 1 ? 'pos' : 'neg' },
    { label: 'Trades', value: _btNum(perf.num_trades), cls: 'neu' },
    { label: 'Retorno Médio/Trade', value: _btPct(perf.avg_trade_pct), cls: _btSignClass(perf.avg_trade_pct) },
    { label: 'Tempo Médio Posição', value: perf.avg_holding_days === null ? '—' : _btNum(perf.avg_holding_days, 1) + ' pregões', cls: 'neu' },
    { label: 'Capital Final', value: fmtBRL(perf.final_equity), cls: _btSignClass(perf.final_equity - perf.initial_capital) }
  ];
  html += '<div class="kpi-grid">';
  kpis.forEach(function(k) {
    html += '<div class="kpi-card"><div class="kpi-label">' + esc(k.label) +
      '</div><div class="kpi-value ' + (k.cls === 'pos' ? 'bt-pos' : (k.cls === 'neg' ? 'bt-neg' : '')) +
      '">' + esc(k.value) + '</div></div>';
  });
  html += '</div>';

  // equity chart
  html += '<div class="chart-section bt-chart-block"><div class="chart-header"><div class="reg-title">Curva de Capital — Estratégia × Buy &amp; Hold</div></div>' +
    '<div class="chart-container"><canvas id="bt-equity-chart"></canvas></div></div>';

  // drawdown + price side by side
  html += '<div class="bt-pair">';
  html += '<div class="chart-section bt-chart-block"><div class="chart-header"><div class="reg-title">Drawdown (Underwater)</div></div>' +
    '<div class="chart-container"><canvas id="bt-dd-chart"></canvas></div></div>';
  html += '<div class="chart-section bt-chart-block"><div class="chart-header"><div class="reg-title">Preço + Entradas/Saídas</div></div>' +
    '<div class="chart-container"><canvas id="bt-price-chart"></canvas></div></div>';
  html += '</div>';

  // trade log — [v1.28.1] headers now MATCH the data alignment
  // (th-num over the right-aligned .val-val cells, th-ctr over the
  // centered reason badges — the old all-left headers over right
  // data read diagonally: "headers and data are not aligned").
  // [v1.28.5] The pairing audit: every entrada has its saída — the
  // engine only books a trade when a position CLOSES (a leftover at
  // the period's end is force-closed at the last close, motivo "fim
  // do período"), so the counts must match and the line says so.
  var trades = r.trades || [];
  var forceClosed = trades.filter(function(t) {
    return t.exit_reason === 'end_of_period';
  }).length;
  html += '<div class="bt-table-wrap"><div class="reg-title">Trade Log — ' +
    trades.length + ' operação(ões)</div>' +
    '<div class="bt-pair-audit">✔ Cada entrada tem sua saída: ' +
    trades.length + ' compra(s) · ' + trades.length + ' venda(s)' +
    (forceClosed
      ? ' · ' + forceClosed + ' encerrada(s) ao fechamento do último pregão (posição ainda aberta no fim do período)'
      : ' · nenhuma posição aberta no fim do período') +
    '.</div>' +
    '<table class="val-table bt-tradelog"><thead><tr><th>Entrada</th>' +
    '<th class="th-num">Preço</th><th>Saída</th>' +
    '<th class="th-num">Preço</th><th class="th-num">Ações</th>' +
    '<th class="th-num">Resultado</th><th class="th-num">Retorno</th>' +
    '<th class="th-num">Dias</th><th class="th-ctr">Motivo</th></tr></thead><tbody>';
  trades.forEach(function(t) {
    html += '<tr><td>' + esc(fmtDate(t.entry_date)) + '</td>' +
      '<td class="val-val">' + _btNum(t.entry_price, 2) + '</td>' +
      '<td>' + esc(fmtDate(t.exit_date)) + '</td>' +
      '<td class="val-val">' + _btNum(t.exit_price, 2) + '</td>' +
      '<td class="val-val">' + _btNum(t.shares) + '</td>' +
      '<td class="val-val ' + (t.pnl > 0 ? 'bt-pos' : (t.pnl < 0 ? 'bt-neg' : '')) + '">' +
      (t.pnl >= 0 ? '+' : '') + fmtBRL(t.pnl) + '</td>' +
      '<td class="val-val ' + (t.return_pct > 0 ? 'bt-pos' : (t.return_pct < 0 ? 'bt-neg' : '')) + '">' +
      _btPct(t.return_pct) + '</td>' +
      '<td class="val-val">' + _btNum(t.holding_days) + '</td>' +
      '<td class="bt-reason-cell"><span class="bt-reason ' + esc(String(t.exit_reason)) + '">' +
      esc(_btReasonLabel(t.exit_reason)) + '</span></td></tr>';
  });
  if (!trades.length) html += '<tr><td colspan="9">Nenhum trade executado.</td></tr>';
  html += '</tbody></table></div>';

  html += '</div>'; // card
  box.innerHTML = html;
  _btMountCharts(r);
}

function _btReasonLabel(reason) {
  return { stop_loss: 'stop', take_profit: 'take profit', signal: 'sinal',
           max_holding: 'prazo máx.', end_of_period: 'fim do período' }[reason] || reason;
}

function _btMountCharts(r) {
  var th = chartTheme();
  var c = r.curves || {};
  var labels = c.labels || [];

  // equity × buy&hold
  var eq = document.getElementById('bt-equity-chart');
  if (eq) {
    if (eq._chart) eq._chart.destroy();
    eq._chart = new Chart(eq.getContext('2d'), {
      type: 'line',
      data: { labels: labels, datasets: [
        { label: 'Estratégia', data: c.equity || [], borderColor: '#0d9488',
          backgroundColor: 'rgba(13,148,136,0.10)', borderWidth: 2, pointRadius: 0,
          tension: 0.1, fill: true },
        { label: 'Buy & Hold', data: c.buy_hold || [], borderColor: '#6b7280',
          borderWidth: 1.5, borderDash: [6, 4], pointRadius: 0, tension: 0.1, fill: false }
      ]},
      options: { responsive: true, maintainAspectRatio: false,
        scales: { x: _btDateScale(10),
                  y: { grid: { color: th.grid }, ticks: { color: th.text } } },
        plugins: { legend: { position: 'top' },
          tooltip: _btDateTooltipLabel(function(ctx) {
            return ctx.dataset.label + ': ' + fmtBRL(ctx.parsed.y);
          }) } }
    });
  }

  // drawdown (underwater, % below peak)
  var dd = document.getElementById('bt-dd-chart');
  if (dd) {
    if (dd._chart) dd._chart.destroy();
    dd._chart = new Chart(dd.getContext('2d'), {
      type: 'line',
      data: { labels: labels, datasets: [
        { label: 'Drawdown %', data: c.drawdown || [], borderColor: '#ef4444',
          backgroundColor: 'rgba(239,68,68,0.15)', borderWidth: 1.5, pointRadius: 0,
          tension: 0.1, fill: { target: 'origin' } }
      ]},
      options: { responsive: true, maintainAspectRatio: false,
        scales: { x: _btDateScale(6),
                  y: { grid: { color: th.grid }, ticks: { color: th.text,
                    callback: function(v) { return v + '%'; } } } },
        plugins: { legend: { display: false }, tooltip: _btDateTooltip() } }
    });
  }

  // price + entry/exit markers (object data keyed by label — Chart.js
  // category parsing places them on the right session)
  var pc = document.getElementById('bt-price-chart');
  if (pc) {
    if (pc._chart) pc._chart.destroy();
    var entries = (c.entries || []).map(function(e) {
      return { x: e.date, y: e.price };
    });
    var exits = (c.exits || []).map(function(e) {
      return { x: e.date, y: e.price };
    });
    pc._chart = new Chart(pc.getContext('2d'), {
      type: 'line',
      data: { labels: labels, datasets: [
        { label: 'Preço', data: c.price || [], borderColor: '#0d9488',
          borderWidth: 1.5, pointRadius: 0, tension: 0.1, fill: false },
        { label: 'Compra', data: entries, showLine: false,
          pointStyle: 'triangle', rotation: 0, radius: 7,
          backgroundColor: '#22c55e', borderColor: '#16a34a' },
        { label: 'Venda', data: exits, showLine: false,
          pointStyle: 'triangle', rotation: 180, radius: 7,
          backgroundColor: '#ef4444', borderColor: '#dc2626' }
      ]},
      options: { responsive: true, maintainAspectRatio: false,
        scales: { x: _btDateScale(6),
                  y: { grid: { color: th.grid }, ticks: { color: th.text,
                    callback: function(v) { return 'R$ ' + _btNum(v, 2); } } } },
        plugins: { legend: { position: 'top' }, tooltip: _btDateTooltip() } }
    });
  }
}

// ── scenario pinning + comparison ──────────────────────────────────────────
function _btScenKey() { return 'webui_bt_scenarios_' + (btState.ticker || ''); }
function _btScenLoad() {
  try {
    var v = JSON.parse(localStorage.getItem(_btScenKey()) || '[]');
    return Array.isArray(v) ? v : [];
  } catch (e) { return []; }
}
function _btScenSave(list) {
  try { localStorage.setItem(_btScenKey(), JSON.stringify(list)); }
  catch (e) { /* quota — keep going with the in-memory copy */ }
}

window.btPinScenario = function() {
  var r = btState.result;
  if (!r) return;
  var list = _btScenLoad();
  if (list.length >= BT_SCEN_MAX) {
    _btScenToast('Máximo de ' + BT_SCEN_MAX + ' cenários fixados — remova um antes.');
    return;
  }
  list.push({ id: Date.now(), label: r.label, summary: _btParamSummary(r.params),
              params: r.params, performance: r.performance,
              curves: r.curves, period: r.period });
  _btScenSave(list);
  _btRenderScenarios();
  _btScenToast('Cenário fixado — ' + list.length + '/' + BT_SCEN_MAX);
};

window.btRemoveScenario = function(id) {
  var list = _btScenLoad().filter(function(s) { return String(s.id) !== String(id); });
  _btScenSave(list);
  _btRenderScenarios();
};

// load a pinned scenario's params back into the form
window.btLoadScenario = function(id) {
  var sc = null;
  _btScenLoad().forEach(function(s) { if (String(s.id) === String(id)) sc = s; });
  if (!sc) return;
  var p = sc.params || {};
  var set = function(id, v) {
    var el = document.getElementById(id);
    if (el && v !== undefined && v !== null) el.value = v;
  };
  set('bt-strategy', p.strategy);
  btStrategyChange();
  set('bt-start', p.start_date);
  set('bt-end', p.end_date);
  set('bt-capital', p.initial_capital);
  set('bt-position', p.position_pct);
  set('bt-maxhold', p.max_holding_days);
  set('bt-stop', p.stop_loss_pct);
  set('bt-take', p.take_profit_pct);
  set('bt-fee', p.fee_brl);
  var es = document.getElementById('bt-exitsignal');
  if (es) es.checked = !!p.exit_on_signal;
  btExitToggle();
  Object.keys(p.thresholds || {}).forEach(function(k) {
    set('bt-th-' + k, p.thresholds[k]);
  });
  // clear preset chips — the dates are now manual
  var bar = document.getElementById('bt-presets');
  if (bar) Array.prototype.forEach.call(
    bar.querySelectorAll('.bt-preset-btn'), function(b) { b.classList.remove('active'); });
  _btScenToast('Parâmetros carregados — execute para revalidar.');
};

function _btScenToast(msg) {
  var root = document.getElementById('bt-root');
  if (!root) return;
  var t = document.createElement('div');
  t.className = 'bt-toast';
  t.textContent = msg;
  root.appendChild(t);
  setTimeout(function() { t.classList.add('show'); }, 10);
  setTimeout(function() {
    t.classList.remove('show');
    setTimeout(function() { if (t.parentNode) t.parentNode.removeChild(t); }, 300);
  }, 2600);
}

function _btRenderScenarios() {
  var box = document.getElementById('bt-scenarios');
  if (!box) return;
  var list = _btScenLoad();
  var html = '<div class="bt-card">';
  html += '<div class="bt-card-title-row"><div class="bt-card-title">Cenários Fixados — ' +
    list.length + '/' + BT_SCEN_MAX + '</div></div>';
  if (!list.length) {
    html += '<div class="bt-empty">Execute um backtest e clique em “📌 Fixar cenário” para comparar estratégias, períodos e parâmetros lado a lado.</div>';
    html += '</div>';
    box.innerHTML = html;
    return;
  }

  // comparison table — [v1.28.1] th-num headers over the right-aligned
  // .val-val cells, th-ctr over the actions column (the same alignment
  // fix as the trade log).
  html += '<div class="bt-table-wrap"><table class="val-table bt-scen-table"><thead><tr>' +
    '<th>Cenário</th><th class="th-num">Retorno</th><th class="th-num">CAGR</th>' +
    '<th class="th-num">Max DD</th><th class="th-num">Sharpe</th>' +
    '<th class="th-num">Win Rate</th><th class="th-num">Alpha</th>' +
    '<th class="th-num">Trades</th><th class="th-ctr"></th></tr></thead><tbody>';
  list.forEach(function(s, i) {
    var p = s.performance || {};
    var color = BT_SCEN_COLORS[i % BT_SCEN_COLORS.length];
    html += '<tr>' +
      '<td><span class="bt-scen-dot" style="background:' + color + '"></span>' +
      '<span class="bt-scen-name">' + esc(s.label) + '</span>' +
      '<div class="bt-scen-sub">' + esc(s.summary) + '</div></td>' +
      '<td class="val-val ' + _btPctCls(p.total_return_pct) + '">' + _btPct(p.total_return_pct) + '</td>' +
      '<td class="val-val ' + _btPctCls(p.cagr_pct) + '">' + _btPct(p.cagr_pct) + '</td>' +
      '<td class="val-val bt-neg">' + _btPct(p.max_drawdown_pct) + '</td>' +
      '<td class="val-val">' + _btNum(p.sharpe_ratio, 2) + '</td>' +
      '<td class="val-val">' + _btPct(p.win_rate_pct, 1) + '</td>' +
      '<td class="val-val ' + _btPctCls(p.alpha_vs_buy_hold) + '">' + _btPct(p.alpha_vs_buy_hold) + '</td>' +
      '<td class="val-val">' + _btNum(p.num_trades) + '</td>' +
      '<td class="bt-scen-actions">' +
      '<button type="button" class="bt-mini-btn" title="Carregar parâmetros no formulário" onclick="btLoadScenario(' + Number(s.id) + ')">↺</button>' +
      '<button type="button" class="bt-mini-btn bt-mini-danger" title="Remover" onclick="btRemoveScenario(' + Number(s.id) + ')">✕</button>' +
      '</td></tr>';
  });
  html += '</tbody></table></div>';

  // overlaid equity curves (union of dates; per-scenario map lookup)
  html += '<div class="chart-section bt-chart-block"><div class="chart-header">' +
    '<div class="reg-title">Curvas de Capital — Cenários Sobrepostos</div></div>' +
    '<div class="chart-container"><canvas id="bt-scen-chart"></canvas></div></div>';
  html += '</div>';
  box.innerHTML = html;
  _btMountScenChart(list);
}

function _btPctCls(v) {
  return v > 0 ? 'bt-pos' : (v < 0 ? 'bt-neg' : '');
}

function _btMountScenChart(list) {
  var cv = document.getElementById('bt-scen-chart');
  if (!cv) return;
  // union of all labels (sorted ISO dates), each scenario → aligned series
  var union = {};
  list.forEach(function(s) {
    ((s.curves || {}).labels || []).forEach(function(l) { union[l] = true; });
  });
  var labels = Object.keys(union).sort();
  var th = chartTheme();
  var datasets = list.map(function(s, i) {
    var cur = s.curves || {};
    var byDate = {};
    (cur.labels || []).forEach(function(l, j) { byDate[l] = (cur.equity || [])[j]; });
    return {
      label: s.label,
      data: labels.map(function(l) {
        return byDate.hasOwnProperty(l) ? byDate[l] : null;
      }),
      borderColor: BT_SCEN_COLORS[i % BT_SCEN_COLORS.length],
      borderWidth: 1.6, pointRadius: 0, tension: 0.1, fill: false, spanGaps: false
    };
  });
  if (cv._chart) cv._chart.destroy();
  cv._chart = new Chart(cv.getContext('2d'), {
    type: 'line',
    data: { labels: labels, datasets: datasets },
    options: { responsive: true, maintainAspectRatio: false,
      scales: { x: _btDateScale(10),
                y: { grid: { color: th.grid }, ticks: { color: th.text } } },
      plugins: { legend: { position: 'top' },
        tooltip: _btDateTooltipLabel(function(ctx) {
          return ctx.dataset.label + ': ' + fmtBRL(ctx.parsed.y);
        }) } }
  });
}

// [v1.4 fix2] Nested subtab picker for grouped payloads (Múltiplos +
// Fundamentos). Toggles the panes that share the nav's parent scope —
// works at both levels (top pills toggle .val-pane siblings, sub-pills
// toggle .val-subpane siblings) because each nav only owns its own level.
// Charts in the newly shown pane get an explicit resize() — Chart.js
// mounted them at 0×0 while the pane was display:none.
window.valSubNav = function(btn, targetId) {
  var nav = btn.closest('.val-subnav');
  if (!nav) return;
  Array.prototype.forEach.call(nav.querySelectorAll('.subtab-btn'), function(b) {
    b.classList.remove('active');
  });
  btn.classList.add('active');
  var scope = nav.parentNode;
  Array.prototype.forEach.call(
    scope.querySelectorAll(':scope > .val-pane, :scope > .val-subpane'),
    function(p) { p.style.display = 'none'; });
  var target = document.getElementById(targetId);
  if (!target) return;
  target.style.display = '';
  Array.prototype.forEach.call(target.querySelectorAll('canvas[data-val-chart]'), function(cv) {
    if (cv._chart) { try { cv._chart.resize(); } catch (e) { /* noop */ } }
  });
};

// [v1.22.1] Latent-XSS hardening (minimax wave 3): the subnav pills used
// to interpolate their target id into an INLINE onclick — data-valsub +
// ONE delegated listener instead (nothing executable is ever built into
// an attribute; the listener lives on document, so htmx-swapped content
// is covered without re-wiring).
document.addEventListener('click', function(ev) {
  var t = ev.target;
  var btn = t && t.closest ? t.closest('[data-valsub]') : null;
  if (btn) window.valSubNav(btn, btn.getAttribute('data-valsub'));
});

// Grouped payload renderer — groups become pills; a group carrying 2+
// subsections gets a second pill row (Retornos | Margens …). Chart configs
// are stashed on panel._valChartCfgs exactly like the flat path, so
// mountValCharts works unchanged.
function renderValGrouped(panel, data) {
  var groups = data.groups || [];
  if (!groups.length) { panel.innerHTML = '<div class="loading">Sem dados</div>'; return; }
  panel._valChartCfgs = {};
  // [v1.28.9] The ⚡ payload-cache provenance note (the financials look).
  var _note = '';
  if (data.cache_note) {
    _note = '<div class="fin-cache-note"><span class="fin-cache-bolt">⚡</span> ' + esc(data.cache_note) + '</div>';
  }
  var html = _note + '<div class="val-subnav">';
  groups.forEach(function(g, gi) {
    html += '<button class="subtab-btn' + (gi === 0 ? ' active' : '') +
            '" data-valsub="' + esc('val-' + panel.id + '-g' + gi) + '">' + valEsc(g.name) + '</button>';
  });
  html += '</div>';
  groups.forEach(function(g, gi) {
    var gid = 'val-' + panel.id + '-g' + gi;
    var subs = g.subsections || [];
    if (subs.length > 1) {
      html += '<div class="val-pane" id="' + gid + '"' + (gi ? ' style="display:none"' : '') + '>';
      html += '<div class="val-subnav val-subnav2">';
      subs.forEach(function(s, si) {
        html += '<button class="subtab-btn' + (si === 0 ? ' active' : '') +
                '" data-valsub="' + esc('val-' + panel.id + '-g' + gi + 's' + si) + '">' + valEsc(s.name) + '</button>';
      });
      html += '</div>';
      subs.forEach(function(s, si) {
        html += '<div class="val-subpane" id="val-' + panel.id + '-g' + gi + 's' + si + '"' +
                (si ? ' style="display:none"' : '') + '>' +
                valSectionsHtml(s.sections || [], panel) + '</div>';
      });
      html += '</div>';
    } else {
      var secs = subs.length ? (subs[0].sections || []) : (g.sections || []);
      html += '<div class="val-pane" id="' + gid + '"' + (gi ? ' style="display:none"' : '') + '>' +
              valSectionsHtml(secs, panel) + '</div>';
    }
  });
  panel.innerHTML = html;
  mountValCharts(panel);
}

// esc()/valEsc live in the helpers section at the top of this file
// (v1.4 defined valEsc here; v1.5 renamed it esc and aliased valEsc).

// [v1.4 fix2] Signed-value coloring — financials parity. Every negative
// number renders red; % values render green (positive) / red (negative) /
// yellow (zero). Non-numeric strings (labels, interpretations, "—") pass
// through untouched. Handles every apply_fmt shape: "-5,67%", "R$ -0,06",
// "-R$ 3,50", "12,34%", "R$ 12,35 mi".
// [v2.0.20] The SIGNED money cell — the shared renderer for the
// columns that read green-positive / red-negative / default-zero (the
// user's asks on Minhas Carteiras' Lucro $ and the IR result columns):
// the leading '+' is STRIPPED ("no need to have + to positive
// values"), a missing value stays the muted em-dash.
function valSignedCellHtml(s) {
  if (s === null || s === undefined || s === '') {
    return '<span class="muted">—</span>';
  }
  var t = String(s).trim();
  var cls = 'val-zero';
  if (t.charAt(0) === '-') cls = 'val-neg';
  else if (t.charAt(0) === '+') cls = 'val-pos';
  else {
    var n = parseFloat(t.replace(/[^\d,-]/g, '').replace(/\./g, '')
      .replace(',', '.'));
    if (!isNaN(n) && n > 0) cls = 'val-pos';
  }
  var body = (t.charAt(0) === '+' || t.charAt(0) === '-') ? t.slice(1) : t;
  return '<span class="' + cls + '">' + valEsc(body) + '</span>';
}

function valNumHtml(s) {
  var t = String(s === null || s === undefined ? '' : s).trim();
  if (!t || t === '—') return valEsc(t);
  // [v1.28.9] Direction glyphs in EVERY table (the Focus Comp. columns
  // today): ▲ green / = yellow / ▼ red — the app's own pos/zero/neg
  // semantics (--color-success / --color-warning / --color-danger).
  // Exact-glyph cells only; sort arrows + KPI arrange buttons are UI
  // chrome, untouched.
  if (t === '▲') return '<span class="val-pos">▲</span>';
  if (t === '▼') return '<span class="val-neg">▼</span>';
  if (t === '=') return '<span class="val-zero">=</span>';
  // [v2.0.15] STATUS-GLYPH cells — "✓ OK" green / "⚠ Divergência" red
  // (the user's ask on the Red Flags subtabs: the ✓/⚠ statuses rendered
  // as plain uncolored text in 2.0.14). Prefix-based, so every status
  // vocabulary reads colored — financeiro's "✓ OK"/"⚠ Divergência",
  // valuation's "✓ OK"/"⚠ Atenção"/"⚠ Distress"/"⚠ Zona cinzenta"/
  // "⚠ Patrimônio negativo"/"⚠ EBITDA negativo"; the neutral "— Sem
  // dado"/"— Sem sentido" stays plain.
  if (t.indexOf('✓') === 0) return '<span class="val-pos">' + valEsc(t) + '</span>';
  if (t.indexOf('⚠') === 0) return '<span class="val-neg">' + valEsc(t) + '</span>';
  // Must look numeric: optional sign, optional R$, optional sign, digit.
  if (!/^-?\s*R?\$?\s*-?\s*\d/.test(t)) return valEsc(t);
  var isPct = t.indexOf('%') >= 0;
  var neg = t.charAt(0) === '-' || t.indexOf('R$ -') >= 0 || t.indexOf('-R$') >= 0;
  var cls = '';
  if (neg) {
    cls = 'val-neg';
  } else if (isPct) {
    var n = parseFloat(t.replace(/[^\d,-]/g, '').replace(/\./g, '').replace(',', '.'));
    cls = (isNaN(n) || n > 0) ? 'val-pos' : (n < 0 ? 'val-neg' : 'val-zero');
  }
  if (!cls) return valEsc(t);
  return '<span class="' + cls + '">' + valEsc(t) + '</span>';
}

// [v1.28.9] Range chip for a value cell/card — the {bg, color, range}
// contract from the server's skills/_colors/* schemes (ROIC/ROE/ROA on
// the valuation grids + KPI, Div Yield / Payout on the proventos KPIs).
// Same .dpa-chip shape the comparison grid and the DPA cells use; no
// chip (or empty bg) → the plain valNumHtml path, untouched.
function valChipHtml(chip, value) {
  if (!chip || !chip.bg) return valNumHtml(value);
  var txt = (value === undefined || value === null || value === '') ? '—' : String(value);
  // [v1.28.10] Range chips keep the "Faixa:" tooltip; a chip without a
  // range (the proventos Tipo badge pastel) falls back to its own tip
  // (the type's formula note) or no tooltip at all.
  var title = '';
  if (chip.range) title = ' title="Faixa: ' + valEsc(chip.range) + '"';
  else if (chip.tip) title = ' title="' + valEsc(chip.tip) + '"';
  return '<span class="dpa-chip" style="background:' + safeColor(chip.bg) +
         ';color:' + safeColor(chip.color) + '"' + title + '>' +
         valEsc(txt) + '</span>';
}

function valKpisHtml(kpis) {
  var h = '<div class="kpi-grid">';
  (kpis || []).forEach(function(k) {
    var tip = k.tooltip || '';
    h += '<div class="kpi-card"' + (tip ? ' title="' + valEsc(tip) + '"' : '') + '>' +
         // [v2.1.1 · the ratio rework] the label text rides its own span
         // (.kpi-label-txt): the Painel's wrap-proof KPI label ellipsizes
         // the TEXT and keeps the ⓘ on the same line ("SELIC MERCADO — 12M").
         '<div class="kpi-label"><span class="kpi-label-txt">' + valEsc(k.label) +
         '</span>' +
         (tip ? ' <span class="val-info">ⓘ</span>' : '') + '</div>' +
         '<div class="kpi-value">' + valChipHtml(k.chip, k.value) +
         // [v2.0.9] The "vs mês anterior" delta chip (claude's roadmap
         // suggestion): the signed percentage-point rider beside the
         // value — green up, red down (the Painel's macro cards).
         (k.delta && k.delta.text
            ? ' <span class="kpi-delta ' +
              // [v2.0.19] openai 3 / claude 4 — dir 0 is NEUTRAL (an
              // exactly flat live quote painted red before).
              (k.delta.dir === 1 ? 'val-pos'
                : (k.delta.dir === -1 ? 'val-neg' : 'val-zero')) + '" ' +
              'title="vs mês anterior">' + valEsc(String(k.delta.text)) + '</span>'
            : '') +
         '</div></div>';
  });
  return h + '</div>';
}

// Sections → HTML. Consecutive chart sections are grouped into a responsive
// grid (fin-charts-grid); chart configs are stashed on panel._valChartCfgs
// (index → config) and mounted by mountValCharts after innerHTML is set.
// [v1.7.2] (a) `pair_with_next` on a non-chart section renders it + the
// NEXT section side by side (val-pair-grid) — the Múltiplos table pairs
// (Múltiplos de Preço | Per-share Values, EBIT | EBITDA). (b) chart
// sections carrying `price_range_selector` (the 5Y history charts) get a
// Tudo/10A/…/1M range bar; the filter runs client-side from chart_data
// itself (valChartRange), so the server doesn't ship the duplicate
// price_full_* arrays the static dashboard's filter needs.
function valSectionsHtml(sections, panel) {
  var html = '';
  var chartBuf = [];
  var cfgs = panel._valChartCfgs = panel._valChartCfgs || {};
  function flushCharts() {
    if (!chartBuf.length) return '';
    var h = '<div class="fin-charts-grid val-charts">';
    chartBuf.forEach(function(sec) {
      var idx = Object.keys(cfgs).length;
      cfgs[idx] = sec.chart_data;
      h += '<div class="chart-section fin-chart-card"><div class="chart-header">' +
           '<div class="reg-title">' + valEsc(sec.title || '') + '</div></div>';
      if (sec.description) h += '<div class="val-desc">' + valEsc(sec.description) + '</div>';
      if (sec.price_range_selector) h += valRangeBarHtml();
      // [v2.1.9] the índices drift chart's COMPANY SELECTOR (the user's
      // ask: "add a box to select which companies i want from each index
      // to show on the Evolução diária do rank") — every member rides
      // the chart config (the movers visible, the rest hidden); the box
      // flips per-member visibility client-side from the stashed chart.
      if (sec.rank_selector) h += valRankSelHtml(sec.rank_selector);
      // [v2.0.10] The section's own chart height (px) — a server-side
      // ask ("increase the height of charts X and Y by 50%") that
      // rides as data instead of a new CSS rule per chart.
      var hstyle = (sec.chart_height && isFinite(sec.chart_height))
        ? ' style="height:' + parseInt(sec.chart_height, 10) + 'px"' : '';
      h += '<div class="chart-container"' + hstyle + '><canvas data-val-chart="' + idx + '"' +
           (sec.price_range_selector ? ' data-val-range="1"' : '') +
           '></canvas></div></div>';
    });
    chartBuf = [];
    return h + '</div>';
  }
  var secs = sections || [];
  for (var i = 0; i < secs.length; i++) {
    var sec = secs[i];
    // [v2.1.1 · the trio rework] full_row — a chart that reads BELOW
    // the side-by-side pair (the Sazonalidade's own position on the
    // proventos overview, the DVA's position on Anual): flush whatever
    // charts buffered, then render this one ALONE in its own grid (a
    // single auto-fit child = the full row).
    if (sec && sec.type === 'chart' && sec.full_row) {
      html += flushCharts();
      chartBuf.push(sec);
      html += flushCharts();
      continue;
    }
    if (sec && sec.type === 'chart') { chartBuf.push(sec); continue; }
    html += flushCharts();
    var nxt = secs[i + 1];
    if (sec && sec.pair_with_next && nxt && nxt.type !== 'chart') {
      html += '<div class="val-pair-grid">' + valSectionHtml(sec) + valSectionHtml(nxt) + '</div>';
      i++;  // the paired section is consumed
      continue;
    }
    // [v2.0.10] layout=side-by-side — CONSECUTIVE sections marked with it
    // share one responsive grid row (the user's ask: the macro Juros
    // Selic/CDI/Meta Copom/TR/Selic acumulada and the Inflação
    // IPCA/IGP-M monthly tables "display side by side" instead of one
    // long vertical stack). Two+ in a row → the grid; a lone one
    // renders alone (no behavior change for unmarked payloads).
    if (sec && sec.layout === 'side-by-side') {
      var group = [sec];
      while (secs[i + 1] && secs[i + 1].layout === 'side-by-side'
             && secs[i + 1].type !== 'chart') {
        group.push(secs[++i]);
      }
      if (group.length > 1) {
        html += '<div class="val-side-grid">' +
          group.map(valSectionHtml).join('') + '</div>';
        continue;
      }
    }
    html += valSectionHtml(sec);
  }
  html += flushCharts();
  return html;
}

// [v1.7.2] Range bar for the 5Y history charts (Tudo/10A/5A/1A/6M/3M/1M) —
// same .range-btn chips as the candlestick bar, scoped per chart card.
function valRangeBarHtml() {
  var ranges = [['all', 'Tudo'], ['10y', '10A'], ['5y', '5A'], ['1y', '1A'],
                ['6m', '6M'], ['3m', '3M'], ['1m', '1M']];
  var h = '<div class="val-range-bar">';
  ranges.forEach(function(r, i) {
    h += '<button type="button" class="range-btn' + (i === 0 ? ' active' : '') +
         '" data-range="' + r[0] + '" onclick="valChartRange(this)">' + r[1] + '</button>';
  });
  return h + '</div>';
}

// ── [v2.1.9] THE ÍNDICES DRIFT SELECTOR — the checkbox box that picks
// which members ride the Evolução diária do rank. The chart ships every
// member (movers visible, others hidden at dataset level); the box flips
// per-member visibility (chart.setDatasetVisibility) from the client, no
// refetch, and keeps the pick in localStorage per index ("a escolha fica
// guardada por índice"). The Padrão button restores the default view.
// [v2.1.12] THE DEFAULT = TOP 5 DO RANK (the user's ask: "by default
// select top 5 from rank") — the button label + the ★ title say so.
function valRankSelHtml(rs) {
  var tickers = rs.tickers || [];
  var movers = rs.movers || [];
  var count = movers.length;
  var h = '<div class="val-rank-sel" data-rs-key="' + valEsc(rs.key || '') + '"' +
         ' data-rs-movers="' + valEsc(movers.join(',')) + '">' +
    '<button type="button" class="range-btn val-rank-btn" onclick="valRankSelToggle(this)"' +
    ' aria-expanded="false">🗂️ Empresas <span class="val-rank-count">' + count +
    '</span> ▾</button>' +
    '<div class="val-rank-panel" hidden>' +
    '<input type="search" class="val-rank-search" placeholder="Buscar ticker…"' +
    ' oninput="valRankSelSearch(this)">' +
    '<div class="val-rank-list">';
  tickers.forEach(function(tk, i) {
    var on = movers.indexOf(tk) >= 0;
    h += '<label class="val-rank-item" data-rs-tk="' + valEsc(tk) + '">' +
      // [v2.1.10] the panel boxes join the SHARED contract (class rs-cb
      // + data-rs-key) — the constituents table's Drift column carries
      // the same attributes, so one key owns BOTH surfaces' state.
      '<input type="checkbox" class="rs-cb" data-rs-key="' + valEsc(rs.key || '') + '"' +
      ' data-rs-tk="' + valEsc(tk) + '"' +
      (on ? ' checked' : '') + ' onchange="valRankSelApply(this)">' +
      '<span class="val-rank-tk">' + valEsc(tk) + '</span>' +
      (on ? '<span class="val-rank-star" title="Um dos 5 primeiros do rank (padrão)">★</span>' : '') +
      '</label>';
  });
  h += '</div>' +
    '<div class="val-rank-foot">' +
    '<button type="button" class="range-btn" onclick="valRankSelDefault(this)">' +
    'Padrão: top 5 do rank</button>' +
    '</div></div></div>';
  return h;
}

function valRankSelChart(wrap) {
  var card = wrap.closest('.chart-section');
  return card ? card.querySelector('canvas') : null;
}

window.valRankSelToggle = function(btn) {
  var wrap = btn.closest('.val-rank-sel');
  if (!wrap) return;
  var panel = wrap.querySelector('.val-rank-panel');
  var open = panel.hasAttribute('hidden');
  if (open) {
    document.querySelectorAll('.val-rank-panel').forEach(function(p) {
      if (p !== panel) p.setAttribute('hidden', '');
    });
    panel.removeAttribute('hidden');
    var s = wrap.querySelector('.val-rank-search');
    if (s) { s.value = ''; valRankSelFilterList(wrap, ''); }
    btn.setAttribute('aria-expanded', 'true');
  } else {
    panel.setAttribute('hidden', '');
    btn.setAttribute('aria-expanded', 'false');
  }
};

function valRankSelFilterList(wrap, q) {
  q = String(q || '').trim().toUpperCase();
  wrap.querySelectorAll('.val-rank-item').forEach(function(it) {
    var tk = it.getAttribute('data-rs-tk') || '';
    it.style.display = (!q || String(tk).toUpperCase().indexOf(q) >= 0) ? '' : 'none';
  });
}

window.valRankSelSearch = function(input) {
  var wrap = input.closest('.val-rank-sel');
  if (wrap) valRankSelFilterList(wrap, input.value);
};

// [v2.1.10] THE SHARED SELECTOR STATE — every checkbox surface (the
// 🗂️ panel AND the constituents table's Drift column) carries
// class="rs-cb" + data-rs-key + data-rs-tk; this one lookup owns them
// all, so the two surfaces can never disagree (a toggle on either one
// flips the same chart line).
function rsInputsFor(key) {
  var sel = 'input.rs-cb[data-rs-key="' + String(key).replace(/["\\\]]/g, '') + '"]';
  try {
    return document.querySelectorAll(sel);
  } catch (e) {
    return [];
  }
}

function valRankSelSet(wrap, set, save) {
  var cv = valRankSelChart(wrap);
  var ch = cv && cv._chart;
  var key = wrap.getAttribute('data-rs-key') || '';
  // [v2.1.12] THE TRACKED SET — the wrap carries the CURRENT pick (every
  // apply/default/init path updates it), so a toggle can ADD or REMOVE
  // one ticker decisively (the union read could not remove a member
  // checked on another surface).
  wrap._rsSet = (set || []).slice();
  var count = 0;
  var seenT = {};
  rsInputsFor(key).forEach(function(cb) {
    var tk = cb.getAttribute('data-rs-tk');
    var on = set ? set.indexOf(tk) >= 0 : false;
    cb.checked = on;
    if (on && !seenT[tk]) { seenT[tk] = 1; count++; }
  });
  if (ch) {
    (ch.data.datasets || []).forEach(function(_ds, i) {
      ch.setDatasetVisibility(i, false);
    });
    (ch.data.datasets || []).forEach(function(ds, i) {
      if (set.indexOf(ds.label) >= 0) ch.setDatasetVisibility(i, true);
    });
    // [v2.1.13] THE LEGEND LISTS ONLY THE VISIBLE LINES — and the
    // filter CANNOT be set here: a post-construction write through
    // Chart.js 4's options proxy (options.plugins.legend.labels.filter
    // = fn) SILENTLY fails (verified in-browser: the proxy hands back
    // a throwaway resolved object per access, so the assignment never
    // reached the live options — the drift chart's legend kept listing
    // EVERY member, the user's "massing and ugly to see"). The filter
    // installs AT CONSTRUCTION in renderValChart (the one path that
    // works — see the _rankSelLegend block there); setDatasetVisibility
    // + update() here is what makes it re-read the visibility.
    ch.update();
  }
  var cnt = wrap.querySelector('.val-rank-count');
  if (cnt) cnt.textContent = String(count);
  if (save !== false) {
    try {
      localStorage.setItem('val-drift-sel:' +
        (wrap.getAttribute('data-rs-key') || ''), JSON.stringify(set));
    } catch (e) { /* private mode — the pick lives for the render */ }
  }
}

window.valRankSelApply = function(input) {
  // [v2.1.12] THE UNSELECT FIX (the user's report: "i can select new
  // tickers, but cant unselect the default ones") — the old apply
  // rebuilt the set as the UNION of every checked rs-cb on the page
  // (the 🗂️ panel AND the constituents table's Drift column). A default
  // member is CHECKED ON BOTH SURFACES, so unchecking it on one still
  // read it checked on the other — the union kept it in the set, the
  // apply re-checked the box the user had just cleared, and a default
  // could NEVER leave. The toggle now acts on the TRACKED SET
  // (wrap._rsSet — the one source of truth every path updates): one
  // click ADDS or REMOVES the ticker, BOTH surfaces re-render from
  // the result, and the pick persists exactly as the user sees it.
  var key = input.getAttribute('data-rs-key') || '';
  var wrap = null;
  try {
    wrap = document.querySelector('.val-rank-sel[data-rs-key="' +
      String(key).replace(/["\\\]]/g, '') + '"]');
  } catch (e) { wrap = null; }
  if (!wrap) wrap = input.closest('.val-rank-sel');
  if (!wrap) return;
  var tk = input.getAttribute('data-rs-tk') || '';
  var cur = Array.isArray(wrap._rsSet) ? wrap._rsSet.slice()
    : (wrap.getAttribute('data-rs-movers') || '').split(',')
        .filter(Boolean);
  var idx = cur.indexOf(tk);
  if (input.checked && idx < 0) cur.push(tk);
  else if (!input.checked && idx >= 0) cur.splice(idx, 1);
  valRankSelSet(wrap, cur, true);
};

window.valRankSelDefault = function(btn) {
  var wrap = btn.closest('.val-rank-sel');
  if (!wrap) return;
  var movers = (wrap.getAttribute('data-rs-movers') || '').split(',')
    .filter(Boolean);
  valRankSelSet(wrap, movers, true);
};

// the persisted pick + the legend filter, applied at mount (mountValCharts
// calls this for every canvas living inside a .val-rank-sel card).
function valRankSelInit(wrap) {
  if (!wrap || wrap._rsInit) return;
  wrap._rsInit = true;
  var saved = null;
  try {
    saved = JSON.parse(localStorage.getItem('val-drift-sel:' +
      (wrap.getAttribute('data-rs-key') || '')) || 'null');
  } catch (e) { saved = null; }
  // [v2.1.10] openai 1.2 — an intentionally EMPTY selection is a
  // VALID saved choice: the old `&& saved.length` read [] as "no
  // saved choice" and resurrected the default movers after a reload
  // that had deliberately hidden every line. Array.isArray now owns
  // the decision; only a missing key (null) falls to the default.
  if (Array.isArray(saved)) {
    var known = {};
    rsInputsFor(wrap.getAttribute('data-rs-key') || '').forEach(function(cb) {
      known[cb.getAttribute('data-rs-tk')] = true;
    });
    var set = saved.filter(function(tk) { return known[tk]; });
    valRankSelSet(wrap, set, false);
  } else {
    var movers = (wrap.getAttribute('data-rs-movers') || '').split(',')
      .filter(Boolean);
    valRankSelSet(wrap, movers, false);
  }
}

// close any open selector on an outside click (one global listener).
document.addEventListener('click', function(e) {
  if (!document.querySelector('.val-rank-panel:not([hidden])')) return;
  if (e.target.closest && e.target.closest('.val-rank-sel')) return;
  document.querySelectorAll('.val-rank-panel').forEach(function(p) {
    p.setAttribute('hidden', '');
  });
  document.querySelectorAll('.val-rank-btn').forEach(function(b) {
    b.setAttribute('aria-expanded', 'false');
  });
});

// [v1.7.2] Client-side range filter for the history charts. The full data
// lives on the canvas (cv._valFull, stashed at mount) — clicking a range
// slices labels + every dataset from the full copy and updates the chart
// in place (no refetch). Labels are ISO dates, so lexicographic compare
// finds the range start. Stale series shorter than the requested range
// degrade to the last point instead of an empty chart.
window.valChartRange = function(btn) {
  var card = btn.closest('.chart-section');
  if (!card) return;
  var cv = card.querySelector('canvas');
  if (!cv || !cv._chart || !cv._valFull) return;
  var range = btn.getAttribute('data-range');
  var full = cv._valFull;
  var start = 0;
  // [v2.0.11] ``end`` is DECLARED (mistral B2): the descending branch
  // assigns it but the ascending branch never reset it, so the value
  // leaked onto window and a later ascending-chart range click sliced
  // with a stale ``end`` from a previous descending chart — up to an
  // empty chart (start > end). One word, gone forever.
  var end;
  if (range !== 'all') {
    var months = { '10y': 120, '5y': 60, '1y': 12, '6m': 6, '3m': 3, '1m': 1 }[range] || 0;
    // [v2.0.8] Two boundary fixes from the external review round:
    // (a) land on day 1 BEFORE subtracting the months — setMonth keeps
    // the day, so Mar 31 minus one month overflowed back into Mar 31
    // (not February), cutting the boundary month out of the window;
    // (b) build the ISO date from the LOCAL components — toISOString()
    // is UTC, and from 21:00 in Brazil (UTC−3) the cutoff silently
    // moved a day late.
    var cutoff = new Date();
    cutoff.setDate(1);
    cutoff.setMonth(cutoff.getMonth() - months);
    var iso = cutoff.getFullYear() + '-' +
      ('0' + (cutoff.getMonth() + 1)).slice(-2) + '-' +
      ('0' + cutoff.getDate()).slice(-2);
    // [v1.15] Monthly YYYY-MM labels (the Inflação family) compare against
    // a YYYY-MM cutoff: "2025-11" is a lexicographic PREFIX of
    // "2025-11-22", so the daily cutoff would wrongly drop the boundary
    // month from the window.
    var _firstLbl = String(full.labels[0] || '');
    if (/^\d{4}-\d{2}$/.test(_firstLbl)) iso = iso.slice(0, 7);
    // [v2.0.10] Direction-aware (the external review's 1.5): the
    // horizontal composition charts reverse their labels (NEWEST
    // first), so "find the first label ≥ cutoff" always matched index 0
    // and the range buttons filtered nothing. Descending labels slice
    // from the last in-window index to the END (the newest tail is
    // already at the front); ascending labels slice from the first
    // in-window index to the end, as always.
    var descending = full.labels.length >= 2 &&
      String(full.labels[0]) > String(full.labels[full.labels.length - 1]);
    if (descending) {
      // newest→oldest: the in-window labels are a PREFIX of the array —
      // cut at the first label older than the cutoff.
      start = 0;
      end = full.labels.length;
      for (var j = 0; j < full.labels.length; j++) {
        if (String(full.labels[j]) < iso) { end = j; break; }
      }
      if (end < 1) end = 1;   // never an empty chart
    } else {
      for (var i = 0; i < full.labels.length; i++) {
        if (String(full.labels[i]) >= iso) { start = i; break; }
      }
      if (start >= full.labels.length) start = Math.max(0, full.labels.length - 1);
    }
  }
  var chart = cv._chart;
  var sliceEnd = (typeof end === 'number') ? end : full.labels.length;
  chart.data.labels = full.labels.slice(start, sliceEnd);
  chart.data.datasets.forEach(function(ds, di) {
    if (full.data[di]) ds.data = full.data[di].slice(start, sliceEnd);
  });
  chart.update('none');
  Array.prototype.forEach.call(btn.parentNode.querySelectorAll('.range-btn'), function(b) {
    b.classList.toggle('active', b === btn);
  });
};

// One generic section renderer — handles every section type the static
// dashboard's report builders emit (table / two_column / ratio_grid /
// heatmap). Chart sections are handled by valSectionsHtml's grouping.
// [v2.1.5] 🌱 SUSTENTABILIDADE badge — ONE renderer for BOTH surfaces
// (the Carteira's Proventos → Sustentabilidade sub-tab table AND the
// company Proventos overview's own section card — one vocabulary can
// never paint two colors for the same verdict): verde = "distribui
// dentro do que ganha" · amarelo = "no limite" · vermelho = "pagando
// mais do que lucra"; no verdict (no valuation data for the ticker)
// reads the muted "sem dados". Soft color-mix tints over the theme's
// own success/warning/danger vars — never the bright solid fills
// (the .ir-paid-btn chip treatment).
function sustBadgeHtml(badge, note) {
  var VOCAB = {
    verde: 'distribui dentro do que ganha',
    amarelo: 'no limite',
    vermelho: 'pagando mais do que lucra'
  };
  var label = badge ? VOCAB[badge] : null;
  var tip = note || '';
  if (!label) {
    return '<span class="sust-badge sust-badge-sem" title="' +
      valEsc(tip || 'Sem dados de payout para este ativo') + '">sem dados</span>';
  }
  return '<span class="sust-badge sust-badge-' + esc(badge) + '" title="' +
    valEsc(tip || label) + '">' + esc(label) + '</span>';
}

function valSectionHtml(sec) {
  if (!sec) return '';
  var t = sec.type;

  if (t === 'heatmap') {
    var h = '<div class="val-section"><div class="reg-title">' + valEsc(sec.title || '') + '</div>';
    if (sec.description) h += '<div class="val-desc">' + valEsc(sec.description) + '</div>';
    h += '<table class="val-table val-heatmap"><thead><tr>';
    (sec.columns || ['Métrica', 'Valor']).forEach(function(c) { h += '<th>' + valEsc(String(c)) + '</th>'; });
    h += '</tr></thead><tbody>';
    (sec.rows || []).forEach(function(row) {
      h += '<tr>';
      row.forEach(function(cell, ci) {
        if (ci === 0) {
          // [v1.24] Column 0 accepts {text, tooltip} cells too (the
          // table branch precedent) — the Histórico heatmap puts the
          // formula tooltip on the metric name. Plain strings pass
          // through untouched (the Valuation heatmap's shape).
          if (cell && typeof cell === 'object') {
            var tip0 = cell.tooltip || '';
            h += '<td class="val-metric"' + (tip0 ? ' title="' + valEsc(tip0) + '"' : '') + '>' +
                 valEsc(cell.text || '—') +
                 (tip0 ? ' <span class="val-info">ⓘ</span>' : '') + '</td>';
          } else {
            h += '<td class="val-metric">' + valEsc(String(cell)) + '</td>';
          }
        } else if (cell && typeof cell === 'object') {
          h += '<td class="val-heat" style="background:' + safeColor(cell.bg) +
               ';color:' + safeColor(cell.color, 'inherit') + '" title="' + valEsc(cell.tooltip || '') + '">' +
               valEsc(cell.text || '—') + '</td>';
        } else {
          h += '<td class="val-val">' + valEsc(String(cell)) + '</td>';
        }
      });
      h += '</tr>';
    });
    return h + '</tbody></table></div>';
  }

  if (t === 'two_column') {
    var h = '<div class="val-two-col">';
    h += valBlockHtml(sec.left_title, sec.left_rows);
    h += valBlockHtml(sec.right_title, sec.right_rows);
    return h + '</div>';
  }

  if (t === 'ratio_grid') {
    var h = '<div class="val-section"><div class="reg-title">' + valEsc(sec.title || '') + '</div>';
    if (sec.description) h += '<div class="val-desc">' + valEsc(sec.description) + '</div>';
    (sec.categories || []).forEach(function(cat) {
      h += '<table class="val-table"><tbody>';
      (cat.items || []).forEach(function(item) {
        h += '<tr><td title="' + valEsc(item.tooltip || '') + '">' + valEsc(item.label || '') +
             (item.tooltip ? ' <span class="val-info">ⓘ</span>' : '') +
             '</td><td class="val-val">' + valChipHtml(item.chip, item.value) + '</td></tr>';
      });
      h += '</tbody></table>';
    });
    return h + '</div>';
  }

  if (t === 'table') {
    // [v1.23] `collapsed` tables (the Histórico mensal convention — the
    // matrix heatmap above carries the same data; the full ledger opens
    // on demand) render inside a <details> that starts CLOSED: the
    // summary carries the title + row count so the user knows what's
    // inside before opening (the val-cat pattern — Todas as métricas).
    var closed = !!sec.collapsed;
    var h = closed
      ? '<details class="val-cat val-collapse"><summary>' +
        '<span class="val-collapse-title">' + valEsc(sec.title || '') + '</span>' +
        '<span class="val-count">(' + (sec.rows || []).length + ' linhas — clique para expandir)</span>' +
        '<span class="val-collapse-chev" aria-hidden="true">▸</span></summary>'
      : '<div class="val-section"><div class="reg-title">' + valEsc(sec.title || '') + '</div>';
    if (sec.description) h += '<div class="val-desc">' + valEsc(sec.description) + '</div>';
    // [v1.28.6] Pill columns are LEFT-aligned — headers AND cells. The
    // old code applied th-num (right-align) to every column > 0, but
    // pill cells (cargo/tipo/ativo/proventos badges) render left-aligned:
    // the Cargo and Tipo headers of the Insiders Movimentações tables read
    // diagonally off their data. Scan the rows once, then skip th-num
    // for any column whose cells carry a pill or a prov badge.
    var pillCols = {};
    (sec.rows || []).forEach(function(row) {
      (row || []).forEach(function(cell, ci) {
        if (cell && typeof cell === 'object' && (cell.pill || cell.prov)) pillCols[ci] = true;
      });
    });
    h += '<table class="val-table"><thead><tr>';
    // [v1.6 fix1] Numeric columns get th-num so the header aligns with the
    // right-aligned val-val data below it (all-left headers over right
    // data made wide tables like Proventos por Ano / DVA read diagonally).
    // [v1.8] Sections carrying `sortable` render click-sortable headers
    // (initValTableSort — the Opções chain/position tables).
    // [v2.0.7] A column entry can be a {box, tooltip, text?} DICT — the
    // COLOR-BOX header (the Ações Evolução "Distribuição por data"
    // bands): `box` is one hex or a LIST of hexes (rendered as a
    // left-to-right gradient strip, the band's palette colors), the
    // range rides the tooltip, an optional `text` beside the box. The
    // sort arrow lives in its OWN span (.th-arrow) so reordering never
    // clobbers the box (initValTableSort's textContent rewrite would).
    (sec.columns || []).forEach(function(c, ci) {
      var cls = (ci > 0 && !pillCols[ci] ? 'th-num' : '');
      if (sec.sortable) cls += ' val-sortable';
      if (c && typeof c === 'object' && (c.box || c.box === '')) {
        var box = Array.isArray(c.box) ? c.box : [c.box];
        var grad = (box.length > 1)
          ? 'linear-gradient(90deg, ' + box.map(function(x) { return safeColor(x); }).join(', ') + ')'
          : safeColor(box[0]);
        h += '<th' + (cls ? ' class="' + cls.trim() + '"' : '') +
             (c.tooltip ? ' title="' + valEsc(c.tooltip) + '"' : '') + '>' +
             '<span class="th-color-box" style="background:' + grad + '"></span>' +
             (c.text ? valEsc(String(c.text)) : '') +
             '<span class="th-arrow"></span></th>';
      } else if (c && typeof c === 'object' && c.text) {
        // [v2.0.11] A {text, tooltip} DICT column (the rank-evolution
        // tables' Δ header and the per-date snapshot columns) — the
        // old path fell to String(c) and rendered "[object Object]".
        h += '<th' + (cls ? ' class="' + cls.trim() + '"' : '') +
             (c.tooltip ? ' title="' + valEsc(c.tooltip) + '"' : '') + '>' +
             valEsc(String(c.text)) + '<span class="th-arrow"></span></th>';
      } else {
        h += '<th' + (cls ? ' class="' + cls.trim() + '"' : '') + '>' + valEsc(String(c)) + '</th>';
      }
    });
    h += '</tr></thead><tbody>';
    (sec.rows || []).forEach(function(row) {
      h += '<tr>';
      (row || []).forEach(function(cell, ci) {
        if (cell && typeof cell === 'object' && cell.price) {
          // [v1.28.3] PRICE-BAND cells — the Ações 22-range
          // palette chip on a table's MAIN price (contract.price_pill's
          // {pill, text, range} riding the cell; acoes.py's Última
          // column). Same solid-chip rendering as the Painel's pills;
          // the cell's own tooltip (the faixa) wins over the pill's
          // default (both name the range).
          h += '<td' + (ci > 0 ? ' class="val-val"' : '') + '>' +
            homePricePill(cell.price, cell.text) + '</td>';
        } else if (cell && typeof cell === 'object' && cell.dpa) {
          // [v1.28.6 fix 1] DPA-RANGE cells — the user's DPA.png ranking
          // (salmon → cream → sage → blues, darker = more awesome) on
          // every proventos value. Solid chip, the price-pill shape;
          // the payload carries {bg, color, range} straight from
          // skills/_colors/dpa.py (single source of truth).
          h += '<td' + (ci > 0 ? ' class="val-val"' : '') + '>' +
            '<span class="dpa-chip" style="background:' + safeColor(cell.dpa.bg) +
            ';color:' + safeColor(cell.dpa.color) + '" title="Faixa de valor (DPA): ' +
            valEsc(cell.dpa.range || '') + '">' +
            (cell.text !== undefined && cell.text !== null ? valEsc(String(cell.text)) : '—') + '</span></td>';
        } else if (cell && typeof cell === 'object' && cell.chip) {
          // [v1.28.10] Generic range-chip cells — the {text, chip} cell
          // contract (the same {bg, color, range} payload valChipHtml
          // renders on the KPI cards / ratio grids / two_column rows,
          // now on table cells): the proventos Anual table's Yield no
          // ano column wears the dividend-yield ladder this way.
          h += '<td' + (ci > 0 ? ' class="val-val"' : '') + '>' +
            valChipHtml(cell.chip, cell.text) + '</td>';
        } else if (cell && typeof cell === 'object' && cell.rs) {
          // [v2.1.10] DRIFT-CHECKBOX cells — the constituents table's
          // Drift column: the SAME checkbox contract the 🗂️ selector
          // panel carries (class rs-cb + data-rs-key + data-rs-tk +
          // onchange=valRankSelApply), so one toggle flips that
          // company's line on the drift chart and both surfaces stay
          // in sync (the pick persists in localStorage per index).
          h += '<td class="rs-cell">' +
            '<input type="checkbox" class="rs-cb" data-rs-key="' +
            valEsc(cell.rs.key || '') + '" data-rs-tk="' +
            valEsc(cell.rs.tk || '') + '"' +
            (cell.rs.on ? ' checked' : '') +
            ' onchange="valRankSelApply(this)"' +
            ' title="Mostrar ' + valEsc(cell.rs.tk || '') +
            ' na Evolução diária do rank"' +
            ' aria-label="Mostrar ' + valEsc(cell.rs.tk || '') +
            ' no gráfico de drift"></td>';
        } else if (cell && typeof cell === 'object' && cell.payers) {
          // [v2.1.11] PAYERS cells — the Calendário de Pagamentos'
          // "Principais Pagadores" column (the user's ask: "apply
          // company name and DPA color schemes to those"): each payer
          // renders as the tkPill (the ending's hue — the company
          // scheme) beside the DPA chip (the payload's own
          // {bg, color, range} from skills/_colors/dpa.py), the same
          // pair the proventos widgets wear.
          var ph = '<td class="payers-cell">';
          (cell.payers || []).forEach(function(p, pi) {
            if (pi > 0) ph += ' <span class="payers-sep">·</span> ';
            ph += tkPillHtml(p.tk);
            if (p.dpa && p.dpa.bg) {
              ph += ' <span class="dpa-chip" style="background:' +
                safeColor(p.dpa.bg) + ';color:' + safeColor(p.dpa.color) +
                '" title="Faixa de valor (DPA): ' + valEsc(p.dpa.range || '') +
                '">' + valEsc(p.val_br || '—') + '</span>';
            } else {
              ph += ' <span class="payers-val">' + valEsc(p.val_br || '—') + '</span>';
            }
          });
          h += ph + '</td>';
        } else if (cell && typeof cell === 'object' && cell.prov) {
          // [v1.28.6 fix 1] PROVENTOS type badges — the user's
          // proventos.png pastels (Dividendo peach · JCP/JRS pink ·
          // Rendimento mauve · Atualização Monetária lavender ·
          // Restituição gold), SOLID background + dark text. The
          // payload carries {bg, color} from skills/_colors/proventos.py.
          h += '<td><span class="prov-badge prov-badge-inline" style="background:' +
            safeColor(cell.prov.bg) + ';color:' + safeColor(cell.prov.color) + '">' +
            valEsc(cell.text || '—') + '</span></td>';
        } else if (cell && typeof cell === 'object' &&
                   (cell.lines || cell.analysis)) {
          // [v2.0.15] RED-FLAGS DETAIL cells — the user's ask ("expand
          // and provide detailes analisys in case like that with
          // Divergência" + the single-line/horizontal-scroll complaint):
          // each period's number line renders as its OWN wrapped row,
          // the computed analysis paragraph as the highlighted block
          // under it, LEFT-aligned (the old val-val right-align read
          // like the text was "pushed to the far right"), and the
          // tooltip rides the cell with its ⓘ marker (the generic
          // object branch renders tooltips on column 0 ONLY — the
          // 2.0.14 {text, tooltip} detail cells silently dropped the
          // "why it diverges" tooltip entirely).
          var rfTip = cell.tooltip || '';
          var rfH = '<td class="rf-lines-cell"' +
                   (rfTip ? ' title="' + valEsc(rfTip) + '"' : '') + '>';
          if (cell.text) {
            rfH += '<div class="rf-lead">' + valEsc(cell.text) +
                   (rfTip ? ' <span class="val-info">ⓘ</span>' : '') + '</div>';
          }
          (cell.lines || []).forEach(function(ln) {
            rfH += '<div class="rf-line">' + valEsc(String(ln)) + '</div>';
          });
          if (cell.analysis) {
            rfH += '<div class="rf-analysis">' + valEsc(cell.analysis) + '</div>';
          }
          h += rfH + '</td>';
        } else if (cell && typeof cell === 'object' && cell.pill) {
          // [v1.26.1] Colored pill cells — the Insiders cargo/tipo
          // vocabulary (each value its own color, stable across the
          // Movimentações / Por Cargo / Por Tipo subtabs). The color
          // rides inline (server palette, single source of truth); the
          // soft background is the same hue at ~8% alpha (hex "14").
          var ptip = cell.tooltip || '';
          h += '<td><span class="ins-pill" style="border-color:' + safeColor(cell.pill) +
               ';color:' + safeColor(cell.pill) + ';background:' + safeColor(cell.pill) + '14"' +
               (ptip ? ' title="' + valEsc(ptip) + '"' : '') + '>' +
               valEsc(cell.text || '—') + '</span></td>';
        } else if (cell && typeof cell === 'object' &&
                   cell.delta && cell.delta.text) {
          // [v2.0.9] DELTA cells — the Ações Evolução table's LAST-DATE
          // row (the user's ask): the day's movement vs the previous
          // snapshot, "+3" green / "-1" red, BEFORE the count with a
          // space between; the tooltip carries the from→to story.
          var dcls = cell.delta.dir === 1 ? 'val-pos' : 'val-neg';
          var dtip = cell.tooltip || '';
          // [v2.0.10] data-sort-value carries the COUNT (the external
          // review's 1.6: the delta + count cell text reads
          // "+3 1.200" and _valSortKey parsed the whole textContent as
          // 31.200 — the sorted number was fabricated; the attribute
          // now wins over textContent).
          var sortv = (cell.text === null || cell.text === undefined)
            ? '' : String(cell.text);
          h += '<td class="val-val" data-sort-value="' + valEsc(sortv) + '"' +
               (dtip ? ' title="' + valEsc(dtip) + '"' : '') +
               '><span class="' + dcls + '">' + valEsc(String(cell.delta.text)) +
               '</span> ' + valNumHtml(cell.text == null ? '—' : String(cell.text)) +
               '</td>';
        } else if (cell && typeof cell === 'object') {
          var tip = cell.tooltip || '';
          // [v1.26.1] Optional link cell (the Proventos IPE announcements
          // date opens the CVM PDF) — renders as a same-tab-safe external
          // anchor; the tooltip stays on the td like every other col-0.
          var inner = valEsc(cell.text || '—');
          if (cell.link && typeof cell.link === 'string' &&
              /^https?:\/\//i.test(cell.link)) {
            inner = '<a href="' + valEsc(cell.link) + '" target="_blank" rel="noopener">' + inner + ' ↗</a>';
          }
          // [v2.0.15] DETAIL columns (ci > 0) get the Red-Flags detail
          // treatment: the old branch rendered {text, tooltip} cells
          // with the tooltip DROPPED (title/ⓘ applied to column 0 only)
          // and, as the table's LAST column, under the td:last-child
          // rule's `white-space: nowrap` + right-align — a long detail
          // text became a single horizontal-scrolling line pushed to
          // the far right (the user's exact 2.0.14 complaint). Detail
          // cells now wrap, left-align and CARRY their tooltip.
          if (ci > 0 && tip) {
            h += '<td class="rf-lines-cell" title="' + valEsc(tip) + '">' +
                 inner + ' <span class="val-info">ⓘ</span></td>';
          } else {
            h += '<td' + (ci === 0 && tip ? ' title="' + valEsc(tip) + '"' : '') + '>' +
                 inner +
                 (ci === 0 && tip ? ' <span class="val-info">ⓘ</span>' : '') + '</td>';
          }
        } else {
          // [v2.0.9] Null cells render "—" (the external review round's
          // finding: the contract ACCEPTS None as a cell, but String(null)
          // became the literal text "null" — valNumHtml can't fix that).
          h += '<td' + (ci > 0 ? ' class="val-val"' : '') + '>' +
               valNumHtml(cell == null ? '—' : String(cell)) + '</td>';
        }
      });
      h += '</tr>';
    });
    h += '</tbody></table>';
    if (sec.note) h += '<div class="val-note">' + valEsc(sec.note) + '</div>';
    return h + (closed ? '</details>' : '</div>');
  }

  // [v2.1.5] SUSTENTABILIDADE — the company Proventos overview's own
  // compact card (the payload's newest section type: payout × lucro ×
  // FCO + the coverage badge, the SAME derivation the Carteira's
  // Proventos → Sustentabilidade sub-tab reads — one walk, two
  // surfaces, they can never disagree). The badge chip (sustBadgeHtml,
  // shared with the Carteira table) + the numbers as ONE inline line
  // ("Payout … · Lucro … · FCO … · Cobertura do caixa … · Distribuição
  // estimada …") + the note under it — a card, not a table: five
  // numbers, one verdict.
  if (t === 'sustentabilidade') {
    var nums = [];
    if (sec.payout_br) nums.push('Payout ' + valEsc(sec.payout_br));
    if (sec.lucro_liquido_br) nums.push('Lucro ' + valEsc(sec.lucro_liquido_br));
    if (sec.fco_br) nums.push('FCO ' + valEsc(sec.fco_br));
    if (sec.cobertura_fco_br) {
      nums.push('Cobertura do caixa ' + valEsc(sec.cobertura_fco_br));
    }
    if (sec.distribuicao_est_br) {
      nums.push('Distribuição estimada ' + valEsc(sec.distribuicao_est_br));
    }
    return '<div class="val-section"><div class="reg-title">' +
      valEsc(sec.title || '') + '</div>' +
      '<div class="sust-card">' + sustBadgeHtml(sec.badge, sec.note) +
      '<span class="sust-nums">' +
      (nums.length ? nums.join(' · ') : '—') + '</span></div>' +
      (sec.note ? '<div class="val-note">' + valEsc(sec.note) + '</div>' : '') +
      '</div>';
  }

  // [v2.1.7] CONSISTÊNCIA — the "é pagador confiável?" read (openai's
  // v2.1.1 pick, ~95% reuse): the classification badge (crescimento
  // consistente · estável · irregular · redução) + the CAGR 3A/5A ·
  // streak · volatilidade · mix Dividendo × JCP inline line — the same
  // card shape the Sustentabilidade badge strip wears.
  if (t === 'consistencia') {
    var VOCAB_CLS = {
      'crescimento consistente': 'verde',
      'estável': 'azul',
      'irregular': 'amarelo',
      'redução': 'vermelho'
    };
    var cls = sec.classification || '';
    var tone = VOCAB_CLS[cls] || 'sem';
    var cnums = (sec.nums || []).join(' · ');
    return '<div class="val-section"><div class="reg-title">' +
      valEsc(sec.title || '') + '</div>' +
      '<div class="sust-card">' +
      '<span class="sust-badge sust-badge-' + esc(tone) + '" title="' +
      valEsc(sec.classification_note || cls) + '">' + valEsc(cls || '—') +
      '</span>' +
      '<span class="sust-nums">' + (cnums || '—') + '</span></div>' +
      (sec.classification_note
        ? '<div class="val-note">' + valEsc(sec.classification_note) + '</div>' : '') +
      '</div>';
  }

  return '';
}

function valBlockHtml(title, rows) {
  var h = '<div class="val-section"><div class="reg-title">' + valEsc(title || '') + '</div>' +
          '<table class="val-table"><tbody>';
  (rows || []).forEach(function(r) {
    var tip = r.tooltip || '';
    h += '<tr><td' + (tip ? ' title="' + valEsc(tip) + '"' : '') + '>' + valEsc(r.label || '') +
         (tip ? ' <span class="val-info">ⓘ</span>' : '') +
         '</td><td class="val-val">' + valChipHtml(r.chip, r.value) + '</td></tr>';
  });
  return h + '</tbody></table></div>';
}

// Fundamentos + Múltiplos share renderValGrouped above (nested subtabs).

// Todas as métricas: collapsible category groups — [v1.4 fix2] ALL closed
// by default (79 metrics is a long wall of tables; users open on demand).
function renderValAll(panel, data) {
  var html = '';
  if (data.cache_note) {
    html += '<div class="fin-cache-note"><span class="fin-cache-bolt">⚡</span> ' + esc(data.cache_note) + '</div>';
  }
  // [v2.0.7] The roadmap's "Export to Excel" — the ratios table THIS
  // pane renders, as a .xlsx download (Grupo / Métrica / Valor / Faixa
  // — the same payload, the same strings; the endpoint builds the
  // workbook with openpyxl).
  var tk = panel.getAttribute('data-ticker') || '';
  if (tk) {
    html += '<div class="val-export-row"><a class="val-export-btn" href="/api/webui/company/' +
            encodeURIComponent(tk) + '/export" download>' +
            '⬇ Exportar .xlsx</a></div>';
  }
  (data.groups || []).forEach(function(g) {
    var n = (g.metrics || []).length;
    html += '<details class="val-cat"><summary>' +
            valEsc(g.name) + ' <span class="val-count">(' + n + ')</span></summary>';
    html += '<table class="val-table"><tbody>';
    (g.metrics || []).forEach(function(m) {
      var tip = m.tooltip || '';
      // [v2.1.0] the "🧮 Como foi calculado?" drilldown is GONE (the
      // user's call: the ⓘ tooltip already carries the same formula —
      // "we either show formula and how it was calculated, or we can
      // remover 🧮"; one home for the formula: the tooltip).
      html += '<tr><td' + (tip ? ' title="' + valEsc(tip) + '"' : '') + '>' + valEsc(m.label) +
             (tip ? ' <span class="val-info">ⓘ</span>' : '') +
             '</td><td class="val-val">' + valChipHtml(m.chip, m.value) + '</td></tr>';
    });
    html += '</tbody></table></details>';
  });
  panel.innerHTML = html || '<div class="loading">Sem dados</div>';
}

// [v1.8 fix1] Returns the x-axis date kind when EVERY label is an ISO
// date string: 'date' (YYYY-MM-DD), 'month' (YYYY-MM — v1.15) or ''
// (empty / non-string / mixed axes). renderValChart uses this to decide
// whether the x-axis is worth formatting (dd/mm/yyyy / jul/2026).
function _isoDateLabels(labels) {
  if (!labels || !labels.length) return '';
  var month = false;
  for (var i = 0; i < labels.length; i++) {
    if (typeof labels[i] !== 'string') return '';
    if (/^\d{4}-\d{2}-\d{2}$/.test(labels[i])) continue;
    if (/^\d{4}-\d{2}$/.test(labels[i])) { month = true; continue; }
    return '';
  }
  return month ? 'month' : 'date';
}

// Mount every chart canvas stashed during HTML build. Chart configs come
// from the server as plain Chart.js {type, data} — options are rebuilt
// client-side with chartTheme() so dark/light mode stays consistent (the
// server's Jinja-oriented options, incl. function-string tooltip callbacks,
// are intentionally discarded).
function mountValCharts(panel) {
  var nodes = panel.querySelectorAll('canvas[data-val-chart]');
  Array.prototype.forEach.call(nodes, function(cv) {
    if (cv._chart) return;
    var idx = parseInt(cv.getAttribute('data-val-chart'), 10);
    // Find the chart_data in the stashed configs (index → config map).
    var cfg = (panel._valChartCfgs || {})[idx];
    if (!cfg) return;
    // [v1.7.2] Range-filterable charts: keep a full copy of labels + each
    // dataset's data BEFORE mounting (valChartRange slices from it, the
    // mounted chart is what gets mutated).
    if (cv.getAttribute('data-val-range') === '1' && cfg && cfg.data) {
      cv._valFull = {
        labels: (cfg.data.labels || []).slice(),
        data: (cfg.data.datasets || []).map(function(d) { return (d.data || []).slice(); })
      };
    }
    renderValChart(cv, cfg);
    // [v2.1.9] the drift selector's persisted pick + the legend filter
    // apply AFTER the chart exists (setDatasetVisibility needs it).
    var _rsWrap = cv.closest('.chart-section');
    _rsWrap = _rsWrap && _rsWrap.querySelector('.val-rank-sel');
    if (_rsWrap) valRankSelInit(_rsWrap);
  });
}

function renderValChart(canvas, cd) {
  if (!cd || !cd.data) return;
  var th = chartTheme();
  var type = cd.type || 'bar';
  // [v1.5] Honor the server's y.beginAtZero (the liquidity/leverage charts
  // ask for it; the client used to discard ALL server options, so bars
  // floated above the baseline). Other options stay client-side (theme).
  // [v1.6 fix1] Honor x/y.stacked too — the Proventos composition charts
  // (Proventos por Ano, Composição Anual, DVA por Exercício) ask for
  // stacked bars, but the discarded option made Chart.js render them
  // GROUPED (each type a side-by-side bar instead of one stacked column).
  var srvScales = ((cd.options || {}).scales) || {};
  var srvY = srvScales.y || {};
  var srvX = srvScales.x || {};
  var datasets = (cd.data.datasets || []).map(function(ds) {
    var d = {};
    for (var k in ds) d[k] = ds[k];
    if (type === 'line' || d.type === 'line') {
      if (d.fill === undefined) d.fill = false;
      if (d.tension === undefined) d.tension = 0.3;
      if (d.borderWidth === undefined) d.borderWidth = 2;
    }
    // [v1.28.10] SIGN-COLORED line datasets — the fluxo Por Investidor
    // acumulado charts ("a line that becomes green when positive, above
    // 0, and red when negative"): a `signLine: true` flag installs the
    // Chart.js segment.borderColor callback a JSON payload can't carry
    // — each segment paints by its END point's sign (green >= 0, red
    // below), so the line turns exactly where it crosses zero. Optional
    // signPos/signNeg hexes override the app's green/red defaults.
    if (d.signLine) {
      var _sp = d.signPos || '#22c55e', _sn = d.signNeg || '#ef4444';
      d.segment = { borderColor: function(ctx) {
        var y1 = ctx.p1 && ctx.p1.parsed ? ctx.p1.parsed.y : null;
        return (y1 === null || y1 === undefined || isNaN(y1) || y1 >= 0) ? _sp : _sn;
      } };
      delete d.signLine; delete d.signPos; delete d.signNeg;
    }
    return d;
  });
  var options;
  if (type === 'radar') {
    // [v1.26.1] Single-dataset radars drop the legend too (same rule as
    // the cartesian branch — the valuation radar's lone "Percentil"
    // entry only repeated the card title).
    var _radarLegend = (datasets.length <= 1);
    options = {
      responsive: true, maintainAspectRatio: false,
      plugins: { legend: { display: !_radarLegend, position: 'top', labels: { color: th.text } } },
      scales: { r: {
        beginAtZero: true, max: 100,
        ticks: { stepSize: 20, color: th.text, backdropColor: 'transparent' },
        grid: { color: th.grid }, angleLines: { color: th.grid },
        pointLabels: { color: th.text, font: { size: 11 } }
      } }
    };
  } else {
    // [v2.0.9] HORIZONTAL charts (the user's uploaded evolucao.png style):
    // a server `indexAxis: 'y'` flips the chart — the VALUE axis is x
    // (stacked + min/max + title read from the server's x config as
    // before), the CATEGORY axis (the labels) is y, and the date-label
    // formatting follows the CATEGORY axis.
    var srvIndex = ((cd.options || {}).indexAxis) === 'y' ? 'y' : 'x';
    var yScale = { grid: { color: th.grid }, ticks: { color: th.text } };
    if (srvY.beginAtZero) yScale.beginAtZero = true;
    if (srvY.stacked) yScale.stacked = true;
    // [v2.0.11] y.reverse too — the Índices "Evolução do rank" movers
    // chart draws rank 1 at the TOP (a line going up on screen = a
    // company RISING in its index — the user's rank-evolution ask).
    if (srvY.reverse) yScale.reverse = true;
    // [v1.17] y.max too — the Ações 100% stacked area sums to exactly
    // 100.00 per date, but float dust (8.87 + 9.14 + … = 100.00000000000001)
    // makes the auto-nice axis jump to 120 and leave dead space on top;
    // the server pins it. [v2.0.9] y.min rides the same opt-in (the
    // horizontal composition chart pins 0–100 on the value axis).
    if (typeof srvY.max === 'number') yScale.max = srvY.max;
    if (typeof srvY.min === 'number') yScale.min = srvY.min;
    if (srvY.title && srvY.title.text) yScale.title = { display: true, text: srvY.title.text };
    var xScale = { grid: { color: th.grid }, ticks: { color: th.text, maxTicksLimit: 14 } };
    if (srvX.stacked) xScale.stacked = true;
    // [v2.0.9] The horizontal twin's own pins (x is the VALUE axis when
    // indexAxis is 'y' — srvX.min joins the honored set).
    if (typeof srvX.max === 'number') xScale.max = srvX.max;
    if (typeof srvX.min === 'number') xScale.min = srvX.min;
    // [v1.7.2] x-axis title too (the history charts label it "Data").
    if (srvX.title && srvX.title.text) xScale.title = { display: true, text: srvX.title.text };
    // [v1.8 fix1] Date axes render in BR format: when EVERY x label is an
    // ISO date (P/C Ratio + Exercícios charts, and the v1.7.2 valuation
    // history charts all ship ISO labels), ticks and tooltip titles are
    // formatted dd/mm/yyyy — the same fmtDate convention as every
    // hardcoded chart config in this file. Labels stay ISO in the payload
    // (valChartRange slices them); non-date axes (strikes, tickers, years)
    // are untouched.
    // [v1.15] Monthly axes: YYYY-MM labels (the Inflação family ships
    // 322-month series) format as "jul/2026" — the same short PT-BR
    // month form the tables use, instead of the raw "2026-07".
    // [v2.0.9] indexAxis 'y': the LABELS live on the y axis — the date
    // formatting follows them there.
    var dateAxis = _isoDateLabels(cd.data.labels);
    var _axisFmt = dateAxis === 'month' ? fmtMonth : fmtDate;
    if (dateAxis) {
      (srvIndex === 'y' ? yScale : xScale).ticks.callback =
        function(v) { return _axisFmt(this.getLabelForValue(v)); };
    }
    var plugins = { legend: { display: true, position: 'top', labels: { color: th.text } } };
    // [v2.1.13] THE RANK-SELECTOR LEGEND FILTER — a chart living inside a
    // rank-selector card (the índices drift chart — its section carries a
    // .val-rank-sel) lists ONLY THE VISIBLE members in its legend. This
    // is the ONE working path for a Chart.js legend filter: AT
    // CONSTRUCTION (a post-construction options write silently fails on
    // Chart.js 4's options proxy — see valRankSelSet). The closure reads
    // the canvas's OWN _chart lazily: the first buildLabels pass runs
    // inside new Chart, BEFORE cv._chart exists, and must degrade to
    // "show all" (the post-construction update() applies the filter).
    var _rsCard = canvas.closest ? canvas.closest('.chart-section') : null;
    if (_rsCard && _rsCard.querySelector('.val-rank-sel')) {
      plugins.legend.labels.filter = function(item) {
        var c = canvas._chart;
        return c ? c.isDatasetVisible(item.datasetIndex) : true;
      };
    }
    if (dateAxis) {
      plugins.tooltip = { callbacks: { title: function(i) { return _axisFmt(i[0].label); } } };
    }
    // [v1.24] Per-dataset `hideLegend` — datasets flagged true stay in
    // the chart (tooltips included) but drop out of the legend. The
    // Histórico 5A band charts draw the mín–máx band as TWO datasets
    // (the fill runs from one to the other); one legend entry tells
    // the story, the second line would only duplicate it.
    // [v2.1.13] COMPOSED with the rank-selector filter above — Chart.js
    // takes ONE filter (the last assignment would silently win, so the
    // rank filter keeps riding first and this block wraps it).
    var _hideDs = (cd.data.datasets || []).map(function(d) {
      return !!(d && d.hideLegend);
    });
    if (_hideDs.some(function(h) { return h; })) {
      var _prevFilter = plugins.legend.labels.filter || null;
      plugins.legend.labels.filter = function(item) {
        if (_prevFilter && !_prevFilter(item)) return false;
        return !(_hideDs && _hideDs[item.datasetIndex]);
      };
    }
    // [v1.26.1] Single-series charts hide the legend — a one-item legend
    // only repeats the card title (Múltiplos de Preço — Comparativo's
    // "Preço", Retornos' "Retornos (%)", Margens, Liquidez, Alavancagem,
    // Sazonalidade, Volume Líquido Mensal/Acumulado, Evolução do Score…).
    // Pies/doughnuts KEEP theirs (the legend IS the category axis there);
    // an explicit server plugins.legend.display always wins over this
    // heuristic (applied right below).
    if (type !== 'pie' && type !== 'doughnut') {
      var _visible = 0;
      (cd.data.datasets || []).forEach(function(d, i) {
        if (!(_hideDs && _hideDs[i])) _visible++;
      });
      if (_visible <= 1) plugins.legend.display = false;
    }
    // [v1.14] Honor the server's plugins.legend (display/position) — the
    // Índices composition doughnuts ship legend off (78-136 slices would
    // be a wall of legend labels; the full table below is the legend).
    // Same cutout/stacked precedent: default stays exactly as before for
    // every chart that does not ask. ([v1.26.1] this now also overrides
    // the single-series suppression above — an explicit server ask wins.)
    var srvLegend = (((cd.options || {}).plugins) || {}).legend;
    if (srvLegend && typeof srvLegend === 'object') {
      if (typeof srvLegend.display === 'boolean') plugins.legend.display = srvLegend.display;
      if (typeof srvLegend.position === 'string') plugins.legend.position = srvLegend.position;
    }
    // [v1.14] Honor the server's tooltipUnit — a JSON-safe way to give
    // pie/doughnut tooltips a suffix with pt-BR value formatting (the
    // composition doughnuts ship "%"; the raw Chart.js tooltip would
    // show "VALE3: 10.886" with an EN dot and no unit). Values format
    // through toLocaleString('pt-BR') — same numerics as every table.
    // [v2.0.9] Horizontal charts (indexAxis 'y') hand the tooltip an
    // OBJECT {x, y} — the value is .x there; pick the axis's own value
    // before formatting.
    var tUnit = (cd.options || {}).tooltipUnit;
    if (tUnit && typeof tUnit === 'string') {
      plugins.tooltip = plugins.tooltip || {};
      plugins.tooltip.callbacks = plugins.tooltip.callbacks || {};
      plugins.tooltip.callbacks.label = function(ctx) {
        var v = ctx.parsed !== undefined ? ctx.parsed : ctx.raw;
        if (v && typeof v === 'object') {
          v = srvIndex === 'y'
            ? (v.x !== undefined ? v.x : ctx.raw)
            : (v.y !== undefined ? v.y : ctx.raw);
        }
        var num = (typeof v === 'number' && isFinite(v))
          ? v.toLocaleString('pt-BR', { maximumFractionDigits: 3 }) : v;
        return (ctx.label ? ctx.label + ': ' : '') + num + tUnit;
      };
    }
    options = {
      responsive: true, maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: plugins,
      scales: {
        x: xScale,
        y: yScale
      }
    };
    // [v2.0.11] Pies/doughnuts carry NO cartesian scales — the generic
    // x/y pair above leaked onto the Índices composition rings (the
    // external review's VLM pass caught it live: numeric tick rails
    // 0–1 and 0–76 behind a doughnut). Chart.js ignores them for the
    // geometry but still DRAWS the axes + gridlines when they are in
    // options — a doughnut now ships clean.
    if (type === 'pie' || type === 'doughnut') {
      delete options.scales;
      options.interaction = { mode: 'nearest', intersect: true };
    }
    // [v2.0.9] indexAxis 'y' — the horizontal layout (the server's
    // option rides through; every other chart keeps the default 'x').
    if (srvIndex === 'y') options.indexAxis = 'y';
    // [v1.17] Honor the server's interaction (mode/intersect) — same
    // opt-in pattern as beginAtZero (v1.5) / stacked (v1.6 fix1) /
    // legend + tooltipUnit (v1.14). The Ações evolution charts ship
    // {mode: 'nearest'} so hovering the 22 stacked bands reads the
    // band under the cursor instead of a wall of 22 tooltip rows
    // (index mode remains the default for every other chart).
    var srvInteraction = ((cd.options || {}).interaction) || null;
    if (srvInteraction && typeof srvInteraction === 'object' &&
        typeof srvInteraction.mode === 'string') {
      options.interaction = { mode: srvInteraction.mode };
      if (typeof srvInteraction.intersect === 'boolean') {
        options.interaction.intersect = srvInteraction.intersect;
      }
    }
    // [v1.7.2] Server-defined secondary axes (y1/y2/…): the Múltiplos
    // history charts are dual-axis (P/L and P/CG on the left; PSR, P/RB
    // and P/DB on the right). Datasets carrying yAxisID would otherwise
    // reference a scale Chart.js never built. Each server axis gets theme
    // defaults + position / title / beginAtZero / grid.drawOnChartArea.
    Object.keys(srvScales).forEach(function(k) {
      if (k === 'x' || k === 'y' || options.scales[k]) return;
      var s = srvScales[k] || {};
      var grid = { color: th.grid };
      if (s.grid && s.grid.drawOnChartArea === false) grid.drawOnChartArea = false;
      var sc = { grid: grid, ticks: { color: th.text } };
      if (s.position) sc.position = s.position;
      if (s.beginAtZero) sc.beginAtZero = true;
      if (s.stacked) sc.stacked = true;
      if (s.title && s.title.text) sc.title = { display: true, text: s.title.text };
      if (s.ticks && s.ticks.maxTicksLimit) sc.ticks.maxTicksLimit = s.ticks.maxTicksLimit;
      options.scales[k] = sc;
    });
    // [v1.9] Honor the server's cutout (doughnut/pie hole — the Acionistas
    // top-5 doughnut ships "60%"; Chart.js defaults to 0 = solid pie).
    // Harmless for every other type (Chart.js ignores cutout elsewhere).
    if ((cd.options || {}).cutout) options.cutout = cd.options.cutout;
  }
  canvas._chart = new Chart(canvas.getContext('2d'), {
    type: type,
    data: { labels: cd.data.labels || [], datasets: datasets },
    options: options
  });
}

// ── Proventos tab [WebUI v1.6] ─────────────────────────────────────────
// 3 lazy subtabs (Visão Geral / Histórico / Anual), same loader contract
// as the Valuation tab: pane._loaded guard set only AFTER a successful
// render (failed subtabs stay retryable). Visão Geral + Anual render the
// generic {kpis, sections} payload with the valuation renderer; Histórico
// has a custom renderer — complete event list with type pills, year
// filter, sortable columns, per-event yield at ex-date and an
// upcoming-payments card.

window.loadProvSubtab = function(sub) {
  var panel = document.getElementById('tab-prov-' + sub);
  // [v2.0.2] _loading — the in-flight guard (the loadOptSubtab pattern;
  // the 2.0.1 double-fetch class: two settles, two identical builds).
  if (!panel || panel._loaded || panel._loading) return;
  var ticker = panel.getAttribute('data-ticker');
  if (!ticker) return;
  panel._loading = true;
  var gen = (panel._gen = (panel._gen || 0) + 1);   // [v2.0.8] this flight's token
  // [v1.7] Generic adapter endpoint (/sections/proventos:<sub>) — same
  // payload via the registry dispatch path.
  fetch('/api/webui/company/' + encodeURIComponent(ticker) + '/sections/proventos:' + sub + '?_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(data) {
      panel._loading = false;
      // [v2.0.8] (a) a superseded request renders nothing — the
      // watchdog's Tentar novamente (or a newer load on the same
      // pane) bumps _gen and this flight's token went stale; (b) a
      // structured _error payload does NOT mark the pane loaded
      // (the old code set _loaded before rendering, so a failed
      // source kept the pane 'loaded' forever and the retry was
      // refused — the external review round's finding).
      if (gen !== (panel._gen || 0)) return;
      if (data && data._error) {
        panel.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>';
        return;
      }
      panel._loaded = true;
      renderProvSubtab(sub, panel, data);
    })
    .catch(function(err) {
      // [v2.0.9] The flight token guards the REJECTION path too
      // (the external review round's P1: the v2.0.8 guard covered
      // success only — a superseded flight's late error could wipe
      // the newer render and re-freeze the pane state).
      if (gen !== (panel._gen || 0)) return;
      panel._loading = false;
      panel.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
};

function renderProvSubtab(sub, panel, data) {
  if (data._error) { panel.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>'; return; }
  if (sub === 'historico') { renderProvHistorico(panel, data); return; }
  // [v2.0.20] Mensal — the custom per-month renderer (the year selector
  // switches table + chart + KPIs from the one all-years payload).
  if (sub === 'mensal') { renderProvMensal(panel, data); return; }
  // overview / anual → KPI cards + generic sections (valuation renderer)
  panel._valChartCfgs = {};
  var html = '';
  if (data.kpis && data.kpis.length) html += valKpisHtml(data.kpis);
  html += valSectionsHtml(data.sections || [], panel);
  panel.innerHTML = html || '<div class="loading">Sem dados</div>';
  mountValCharts(panel);
}

// Per-share BRL with 6 decimals — [v1.28.6 fix 1] the user's ask: one
// fixed form (R$ 1,130000 · R$ 0,994671) so every table compares at a
// glance. The old 2-4 decimals mixed forms row to row.
// [v2.0.20] MENSAL — the per-month subtab's renderer (the custom path
// the histόrico precedent set): the ONE payload carries every year's
// 12-month rows; the year SELECTOR (default = the server's current
// year) re-renders table + chart + the year KPIs client-side — "when
// you change that year, all the data adapts" with zero refetch.
// [v2.1.1] THE TRIO (the user's ask: "there are 3 charts in anual —
// you still missing one of them: Composição Anual por Tipo (R$/ação)
// chart to be added to mensal with monthly data instead, and make
// those charts side by side as on anual"): the Mensal page now reads
// THE SAME structure as the Anual subtab — (1) the composition
// (stacked by type, renamed "Composição Mensal por Tipo" to pair
// 1:1 with the Anual's own) and (2) the yield line, SIDE BY SIDE in
// one fin-charts-grid (the Anual's own pair layout), then (3) the
// whole-history MONTHLY composition (the Anual's "Composição Anual
// por Tipo" with monthly data instead — every event-bearing month,
// MM/AAAA).
// [v2.1.2] ALL THREE SIDE BY SIDE, ONE GRID (the user's ask — the
// Anual IS the template: "has 3 charts side by side"): the histórico
// card JOINS the pair's own fin-charts-grid (its own grid row is
// GONE), AND it reads the VALUE of the proventos in R$ (the payload's
// history.value twin — rate × total de ações, the DVA chart's own
// presentation) with the R$/ação series as the fallback when no
// share count exists. The yield line keeps its gaps honest but the
// LINE SHOWS (spanGaps) — "even if its not continuos, show line".
function renderProvMensal(panel, data) {
  panel._provMensal = data;
  var years = data.years || [];
  var year = data.year || (years[0] || '');
  var hist = data.history || {};
  var histVal = hist.has_value ? hist : null;
  var histUnit = hist.unit || '';
  // [v2.1.4] THE TITLE CONTRACT — the R$ VALUE mode when the twin
  // exists (the DVA chart's own presentation), the R$/ação fallback
  // otherwise (the same pair of titles the Anual ships).
  var histUnitLabel = histVal ? valEsc(histUnit) : 'R$/ação';
  var histTitle = 'Composição Mensal por Tipo (' + histUnitLabel + ') — ';
  var h = '<div class="cart-ir-bar">' +
    '<label class="cart-year-picker">Ano ' +
    '<select id="prov-mensal-sel">' +
    years.map(function(y) {
      return '<option value="' + valEsc(y) + '"' +
        (y === year ? ' selected' : '') + '>' + valEsc(y) + '</option>';
    }).join('') + '</select></label>' +
    '<span class="muted">Agregação mensal por data-ex</span></div>' +
    '<div id="prov-mensal-body">' +
    provMensalBodyHtml(data, year) + '</div>' +
    // [v2.1.2] The TRIO rides ONE fin-charts-grid — all three side by
    // side, the Anual template's own layout.
    // [v2.1.4] THE HEADER PATTERN FOLLOWS THE GENERIC RENDERER (the
    // user's ask — "chart names and text are by columns, untile the
    // other pages... i want them all to follow same pattern"): the
    // chart-header carries the TITLE alone again and the val-desc
    // sits BELOW the header, exactly like valSectionsHtml renders
    // every other page's charts (the v2.1.2 layout had the desc
    // INSIDE the flex .chart-header, side by side with the title).
    // [v2.1.4] the descriptions are ONE-LINERS (the user's ask — "we
    // dont need massive texts explaning those charts").
    '<div class="fin-charts-grid val-charts">' +
    '<div class="chart-section fin-chart-card">' +
    '<div class="chart-header">' +
    '<div class="reg-title" id="prov-mensal-c-title">Composição Mensal por Tipo (R$/ação) — ' +
    valEsc(year) + '</div></div>' +
    '<div class="val-desc">Os 12 meses do ano — os meses sem provento ficam em zero.</div>' +
    '<div class="chart-container"><canvas id="prov-mensal-canvas"></canvas>' +
    '</div></div>' +
    '<div class="chart-section fin-chart-card">' +
    '<div class="chart-header">' +
    '<div class="reg-title" id="prov-mensal-y-title">Yield de cada mês (%) — ' +
    valEsc(year) + '</div></div>' +
    '<div class="val-desc">Total do mês ÷ último fechamento do mês — a linha liga os meses com preço.</div>' +
    '<div class="chart-container"><canvas id="prov-mensal-yield"></canvas>' +
    '</div></div>' +
    '<div class="chart-section fin-chart-card">' +
    '<div class="chart-header">' +
    '<div class="reg-title" id="prov-mensal-h-title">' + histTitle + valEsc(year) + '</div></div>' +
    '<div class="val-desc">' + (histVal
      ? 'O valor estimado distribuído por mês (' + histUnitLabel + ') — os 12 meses no eixo.'
      : 'Os 12 meses do ano, empilhados por tipo.') + '</div>' +
    '<div class="chart-container"><canvas id="prov-mensal-hist"></canvas>' +
    '</div></div>' +
    '</div>';
  panel.innerHTML = h;
  var sel = panel.querySelector('#prov-mensal-sel');
  if (sel) {
    sel.addEventListener('change', function() {
      var y = sel.value || year;
      var body = panel.querySelector('#prov-mensal-body');
      if (body) body.innerHTML = provMensalBodyHtml(data, y);
      var t1 = panel.querySelector('#prov-mensal-c-title');
      if (t1) t1.textContent = 'Composição Mensal por Tipo (R$/ação) — ' + y;
      var t2 = panel.querySelector('#prov-mensal-y-title');
      if (t2) t2.textContent = 'Yield de cada mês (%) — ' + y;
      // [v2.1.4] the third chart follows the year selector now (the
      // user's ask: "display just per year") — one title + one data
      // set per year, all 12 months.
      var t3 = panel.querySelector('#prov-mensal-h-title');
      if (t3) t3.textContent = histTitle + y;
      provMensalChart(panel, y);
    });
  }
  provMensalChart(panel, year);
}

// The mensal body: the year's KPI row + the 12-month table.
function provMensalBodyHtml(data, year) {
  var rows = (data.months || {})[year] || [];
  var ys = ((data.year_summary || {})[year]) || {};
  var h = '<div class="kpi-grid">';
  function kpi(label, val, tip) {
    h += '<div class="kpi-card"' + (tip ? ' title="' + valEsc(tip) + '"' : '') +
      '><div class="kpi-label">' + valEsc(label) + '</div>' +
      '<div class="kpi-value">' + val + '</div></div>';
  }
  kpi('Total no ano', valEsc(ys.total_br || '—'),
      'Total distribuído por ação no ano (por data-ex).');
  kpi('Eventos', valEsc(String(ys.events != null ? ys.events : '—')),
      'Eventos com valor por ação no ano.');
  kpi('Melhor mês',
     (ys.best_month ? valEsc(ys.best_month.label + ' · ' + ys.best_month.br)
       : '<span class="muted">—</span>'),
     'O mês que mais distribuiu no ano.');
  h += '<div class="kpi-card" title="Yield no ano = total ÷ fechamento de 31/12.">' +
    '<div class="kpi-label">Yield no ano</div><div class="kpi-value">' +
    (ys.yield && ys.yield.text
      ? valChipHtml(ys.yield.chip, ys.yield.text)
      : '<span class="muted">—</span>') + '</div></div>';
  h += '</div>';
  if (!rows.length) {
    h += '<div class="cart-empty"><h3>💡 Sem eventos em ' + valEsc(year) +
      '</h3><p>Nenhum provento com data-ex neste ano.</p></div>';
    return h;
  }
  h += '<div class="cart-table-wrap"><table class="val-table cart-table">' +
    '<thead><tr><th>Mês</th><th class="th-num">Eventos</th>' +
    '<th class="th-num">Dividendos</th><th class="th-num">JCP</th>' +
    '<th class="th-num">Rendimento</th><th class="th-num">Total</th>' +
    '<th class="th-num" title="Total do mês ÷ total do mês anterior COM eventos">Δ% mês anterior</th>' +
    '<th class="th-num" title="Total do mês ÷ último fechamento do mês">Yield no mês</th>' +
    '</tr></thead><tbody>';
  rows.forEach(function(r) {
    function cell(c) {
      if (!c || c === '—') return '<span class="muted">—</span>';
      if (c.dpa) {
        return '<span class="dpa-chip" style="background:' + safeColor(c.dpa.bg) +
          ';color:' + safeColor(c.dpa.color) + '" title="Faixa de valor (DPA): ' +
          valEsc(c.dpa.range || '') + '">' + valEsc(String(c.text)) + '</span>';
      }
      if (c.chip) return valChipHtml(c.chip, c.text);
      return valEsc(String(c.text));
    }
    h += '<tr><td><b>' + esc(r.label) + '</b></td>' +
      '<td class="val-val">' + esc(String(r.events)) + '</td>' +
      '<td class="val-val">' + cell(r.div) + '</td>' +
      '<td class="val-val">' + cell(r.jcp) + '</td>' +
      '<td class="val-val">' + cell(r.rend) + '</td>' +
      '<td class="val-val">' + cell(r.total) + '</td>' +
      '<td class="val-val">' + (r.delta_br === '—'
        ? '<span class="muted">—</span>'
        : valNumHtml(r.delta_br)) + '</td>' +
      '<td class="val-val">' + cell(r.yield) + '</td></tr>';
  });
  h += '</tbody></table></div>';
  return h;
}

// The mensal charts: [v2.1.0] the 12-month axis (the months WITHOUT
// proventos stay at zero — the user's ask: "dont hide months without
// proventos") + the raw numbers from the payload (no more re-parsing
// the PT-BR chip strings). [v2.1.1] THREE charts now: the stacked
// composition + the yield line (both re-mount per year change) + the
// whole-history monthly composition (static per payload). And the
// yield line preserves NULL (openai 1.2 — the server ships yield_raw:
// null when the month's closing price is missing; the old code turned
// it into a fake 0% observation. Chart.js renders null as a GAP — a
// missing price is not a zero yield; the composition chart keeps its
// zeros, they are real "no provento" observations).
function provMensalChart(panel, year) {
  var data = panel._provMensal || {};
  var rows = (data.months || {})[year] || [];
  var byM = {};
  rows.forEach(function(r) { byM[r.m] = r; });
  var labels = [];
  var divS = [], jcpS = [], rendS = [], yldS = [];
  var MONTHS = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun',
                'jul', 'ago', 'set', 'out', 'nov', 'dez'];
  for (var m = 1; m <= 12; m++) {
    var r = byM[m];
    labels.push(MONTHS[m - 1]);
    divS.push(r ? (Number(r.div_raw) || 0) : 0);
    jcpS.push(r ? (Number(r.jcp_raw) || 0) : 0);
    rendS.push(r ? (Number(r.rend_raw) || 0) : 0);
    // [v2.1.1] openai 1.2 — null stays null (a missing price is a
    // GAP, not a 0% yield).
    yldS.push(r && r.yield_raw != null ? Number(r.yield_raw) * 100 : null);
  }
  var pal = data.palette || {};
  var th = chartTheme();
  var canvas = panel.querySelector('#prov-mensal-canvas');
  if (canvas && typeof Chart !== 'undefined') {
    if (canvas._chart) canvas._chart.destroy();
    canvas._chart = new Chart(canvas.getContext('2d'), {
      type: 'bar',
      data: {
        labels: labels,
        datasets: [
          { label: 'Dividendo', data: divS,
            backgroundColor: pal.div || '#F9CEA2', borderWidth: 0 },
          { label: 'JCP', data: jcpS,
            backgroundColor: pal.jcp || '#ECA6A6', borderWidth: 0 },
          { label: 'Rendimento', data: rendS,
            backgroundColor: pal.rend || '#DCB1C4', borderWidth: 0 },
        ],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { labels: { color: th.text } } },
        scales: {
          x: { stacked: true, grid: { color: th.grid },
               ticks: { color: th.text } },
          y: { stacked: true, beginAtZero: true, grid: { color: th.grid },
               ticks: { color: th.text } },
        },
      },
    });
  }
  // [v2.1.0] The yield line — the Anual subtab's "Yield de cada ano",
  // cut per month for the selected year.
  // [v2.1.2] TWO contract fixes: (1) spanGaps — the user's ask ("even
  // if its not continuos, show line"): the months without a closing
  // price stay null (a gap is honest — dado ausente não é zero) but
  // the LINE CONNECTS the points that exist; (2) openai 1.3 — the
  // two-point minimum: fewer than 2 valid observations is not a
  // time-series, the canvas renders the PT-BR empty state IN PLACE
  // (the trio's layout position preserved, no chart manufactured).
  var validYieldPoints = yldS.filter(function(v) {
    return v !== null && v !== undefined && isFinite(v);
  }).length;
  var yldCanvas = panel.querySelector('#prov-mensal-yield');
  // [v2.1.3 · mistral 1] THE CANVAS SURVIVES THE EMPTY STATE (the
  // empty year no longer kills the chart for the session): the old
  // branch replaced the chart container's innerHTML, DESTROYING the
  // #prov-mensal-yield canvas — the year selector re-calls only this
  // function, so every later year found yldCanvas === null and
  // neither branch ran (a dead chart + the stale "Sem preços…"
  // message while the table showed a full year). Now the canvas is
  // just HIDDEN behind a toggled sibling message, and the mount
  // branch removes the sibling and restores the canvas first.
  if (yldCanvas) {
    var yldBox = yldCanvas.closest('.chart-container');
    var yldEmpty = yldBox ? yldBox.querySelector('.prov-chart-empty') : null;
    if (validYieldPoints < 2) {
      yldCanvas.style.display = 'none';
      if (yldBox && !yldEmpty) {
        yldBox.insertAdjacentHTML('beforeend',
          '<div class="prov-chart-empty">💡 Sem preços de ' +
          'fechamento suficientes para desenhar o yield do mês — o gráfico ' +
          'precisa de pelo menos 2 meses com fechamento.</div>');
      }
    } else if (typeof Chart !== 'undefined') {
      yldCanvas.style.display = '';
      if (yldEmpty && yldEmpty.parentNode) {
        yldEmpty.parentNode.removeChild(yldEmpty);
      }
      if (yldCanvas._chart) yldCanvas._chart.destroy();
      yldCanvas._chart = new Chart(yldCanvas.getContext('2d'), {
        type: 'line',
        data: {
          labels: labels,
          datasets: [{
            label: 'Yield no mês (%)', data: yldS,
            borderColor: '#16a34a', tension: 0.25,
            backgroundColor: 'rgba(22, 163, 74, 0.12)', fill: true,
            spanGaps: true,
          }],
        },
        options: {
          responsive: true, maintainAspectRatio: false,
          plugins: { legend: { labels: { color: th.text } } },
          scales: {
            x: { grid: { color: th.grid }, ticks: { color: th.text } },
            y: { beginAtZero: true, grid: { color: th.grid },
                 ticks: { color: th.text } },
          },
        },
      });
    }
  }
  // [v2.1.1] Chart 3 — the monthly composition stacked by type.
  // [v2.1.4] THE YEAR-SCOPED REWORK (the user's ask: "display just per
  // year and dont skip months if empty"): the chart reads the
  // SELECTED year's own block from the payload's history.years map —
  // all 12 months on the axis (zero floor, no skipped months), the R$
  // VALUE twin when it exists (None months = no share count, honest
  // gaps), the R$/ação fallback otherwise.
  var hist = data.history || {};
  var histYears = hist.years || {};
  var hy = histYears[year];
  var histCanvas = panel.querySelector('#prov-mensal-hist');
  if (histCanvas && typeof Chart !== 'undefined' && hy) {
    if (histCanvas._chart) histCanvas._chart.destroy();
    var useVal = hist.has_value && hy.value;
    var src3 = useVal ? hy.value : (hy.share || {});
    histCanvas._chart = new Chart(histCanvas.getContext('2d'), {
      type: 'bar',
      data: {
        labels: labels,
        datasets: [
          { label: 'Dividendo', data: (src3.div || []).slice(0, 12),
            backgroundColor: pal.div || '#F9CEA2', borderWidth: 0 },
          { label: 'JCP', data: (src3.jcp || []).slice(0, 12),
            backgroundColor: pal.jcp || '#ECA6A6', borderWidth: 0 },
          { label: 'Rendimento', data: (src3.rend || []).slice(0, 12),
            backgroundColor: pal.rend || '#DCB1C4', borderWidth: 0 },
        ],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { labels: { color: th.text } } },
        scales: {
          x: { stacked: true, grid: { display: false },
               ticks: { color: th.text } },
          y: { stacked: true, beginAtZero: true, grid: { color: th.grid },
               ticks: { color: th.text } },
        },
      },
    });
  }
}

// Reuse the pane's own chart-theme helper (chartTheme, top of file)
// for the mensal chart.
var _provRateFmt = null;
function provFmtRate(v) {
  if (v === null || v === undefined) return '<span class="muted">—</span>';
  if (!_provRateFmt) _provRateFmt = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 6, maximumFractionDigits: 6 });
  return 'R$ ' + _provRateFmt.format(Number(v));
}

// [v1.28.6 fix 1] The DPA-range chip for a rate — the payload's
// rate_color ({bg, color, range} from skills/_colors/dpa.py) painted
// as the solid chip; plain text when the color is missing.
function provRateCell(e) {
  if (e.rate === null || e.rate === undefined) return '<span class="muted">—</span>';
  var c = e.rate_color;
  if (c && c.bg) {
    return '<span class="dpa-chip" style="background:' + safeColor(c.bg) +
      ';color:' + safeColor(c.color) + '" title="Faixa de valor (DPA): ' +
      valEsc(c.range || '') + '">' + provFmtRate(e.rate) + '</span>';
  }
  return provFmtRate(e.rate);
}

// [v1.28.10] The dividend-yield-range chip for the event's Yield Ex —
// the payload's yield_color ({bg, color, range} from
// skills/_colors/divyield.py — the same ladder the KPI card and the
// Anual table's Yield no ano column wear), solid chip over the % text;
// the sign-colored plain text when the color is missing.
function provYieldCell(e) {
  if (e.yield_ex === null || e.yield_ex === undefined || isNaN(e.yield_ex)) {
    return '<span class="muted">—</span>';
  }
  var c = e.yield_color;
  var pct = (e.yield_ex * 100).toFixed(2).replace('.', ',') + '%';
  if (c && c.bg) {
    return '<span class="dpa-chip" style="background:' + safeColor(c.bg) +
      ';color:' + safeColor(c.color) + '" title="Faixa (dividend yield): ' +
      valEsc(c.range || '') + '">' + pct + '</span>';
  }
  var color = e.yield_ex < 0 ? 'var(--color-danger)' :
              (e.yield_ex > 0 ? 'var(--color-success)' : 'var(--color-warning)');
  return '<span style="color: ' + color + '">' + pct + '</span>';
}

function provBadge(ev, tooltips) {
  var tip = (tooltips || {})[ev.type] || '';
  return '<span class="prov-badge prov-badge-' + esc(ev.type_key) + '"' +
         (tip ? ' title="' + esc(tip) + '"' : '') + '>' + esc(ev.type) + '</span>';
}

var PROV_COLS = [
  { key: 'ex_date',     label: 'Data Ex' },
  { key: 'pay_date',    label: 'Pagamento' },
  { key: 'approved_on', label: 'Aprovação' },
  { key: 'type',        label: 'Tipo', ctr: true },
  { key: 'rate',        label: 'Valor/Ação', num: true, tip: 'Valor por ação conforme divulgado pela B3 (JCP: valor bruto).' },
  { key: 'yield_ex',    label: 'Yield Ex', num: true, tip: 'Yield do evento = valor por ação ÷ último fechamento ANTES da data-ex.' },
  { key: 'related_to',  label: 'Relativo a' }
];

function provHeadHtml(panel) {
  var st = panel._provState;
  var h = '';
  PROV_COLS.forEach(function(c) {
    var arrow = '';
    if (st.sortKey === c.key) arrow = st.sortDir > 0 ? ' ▲' : ' ▼';
    // [v1.6 fix1] Header alignment matches the data cells: numeric columns
    // (Valor/Ação, Yield Ex) right, Tipo centered (badge column).
    var cls = 'sortable';
    if (c.num) cls += ' th-num';
    else if (c.ctr) cls += ' th-ctr';
    h += '<th class="' + cls + '" data-prov-sort="' + c.key + '"' +
         (c.tip ? ' title="' + esc(c.tip) + '"' : '') + '>' + esc(c.label) + arrow + '</th>';
  });
  return h;
}

function provRowsHtml(panel) {
  var st = panel._provState, data = panel._provData;
  var rows = (data.events || []).filter(function(e) {
    if (st.type !== 'all' && e.type_key !== st.type) return false;
    if (st.year !== 'all' && String(e.year || '') !== String(st.year)) return false;
    return true;
  });
  var k = st.sortKey, dir = st.sortDir;
  rows.sort(function(a, b) {
    var va = a[k], vb = b[k];
    if (typeof va === 'number' && typeof vb === 'number') return (va - vb) * dir;
    va = (va === null || va === undefined || va === '') ? '' : String(va);
    vb = (vb === null || vb === undefined || vb === '') ? '' : String(vb);
    if (va === '' && vb === '') return 0;
    if (va === '') return 1;   // empties always last, regardless of direction
    if (vb === '') return -1;
    return va.localeCompare(vb, 'pt-BR') * dir;
  });
  var h = '';
  rows.forEach(function(e) {
    var rowTip = e.remarks ? ' title="' + esc(e.remarks) + '"' : '';
    h += '<tr' + (e.future ? ' class="prov-future-row"' : '') + rowTip + '>';
    h += '<td>' + (e.ex_date ? fmtDate(e.ex_date) : '<span class="muted">—</span>') + '</td>';
    h += '<td>' + (e.pay_date ? fmtDate(e.pay_date) : '<span class="muted">—</span>') +
         (e.future ? ' <span class="prov-chip">futuro</span>' : '') + '</td>';
    h += '<td>' + (e.approved_on ? fmtDate(e.approved_on) : '<span class="muted">—</span>') + '</td>';
    h += '<td>' + provBadge(e, data.type_tooltips || {}) + '</td>';
    h += '<td class="val-val">' + provRateCell(e) + '</td>';
    h += '<td class="val-val">' + provYieldCell(e) + '</td>';
    h += '<td>' + esc(e.related_to || '—') + '</td>';
    h += '</tr>';
  });
  if (!rows.length) h = '<tr><td colspan="7" class="muted">Nenhum evento com os filtros atuais.</td></tr>';
  return h;
}

function provYearOptions(data, current) {
  var h = '<option value="all"' + (String(current) === 'all' ? ' selected' : '') + '>Todos os anos</option>';
  (data.years || []).forEach(function(y) {
    h += '<option value="' + esc(String(y)) + '"' + (String(current) === String(y) ? ' selected' : '') + '>' + esc(String(y)) + '</option>';
  });
  return h;
}

// [v2.0.12] The Histórico sort state across pane re-renders (qwen's
// roadmap item): the panel element is FRESH on every re-render, so
// _provState (sort key/direction) reset to the ex_date default each
// time — a re-opened pane lost the user's sort. The key/direction now
// ride sessionStorage KEYED BY TICKER (only the SORT: the type/year
// filters are one-off queries, the sort is the reading preference).
function provSortStore(panel) {
  return 'webui:provHistSort:' +
    (panel.getAttribute('data-ticker') || '');
}
function provLoadSort(panel) {
  try {
    var raw = sessionStorage.getItem(provSortStore(panel));
    if (!raw) return null;
    var s = JSON.parse(raw);
    if (s && typeof s.sortKey === 'string'
        && PROV_COLS.some(function(c) { return c.key === s.sortKey; })
        && (s.sortDir === 1 || s.sortDir === -1)) {
      return { sortKey: s.sortKey, sortDir: s.sortDir };
    }
  } catch (e) { /* private mode / quota — the default still applies */ }
  return null;
}
function provSaveSort(panel, st) {
  try {
    sessionStorage.setItem(provSortStore(panel),
      JSON.stringify({ sortKey: st.sortKey, sortDir: st.sortDir }));
  } catch (e) { /* never break the render for a storage miss */ }
}

function renderProvHistorico(panel, data) {
  panel._provData = data;
  if (!panel._provState) {
    // [v2.0.12] a saved sort (keyed by ticker) survives the pane
    // re-render — the default only applies when none was saved.
    var saved = provLoadSort(panel);
    panel._provState = saved
      ? { type: 'all', year: 'all', sortKey: saved.sortKey,
          sortDir: saved.sortDir }
      : { type: 'all', year: 'all', sortKey: 'ex_date', sortDir: -1 };
  }
  var st = panel._provState;
  var evs = data.events || [];
  var upcoming = evs.filter(function(e) { return e.future; });
  var tips = data.type_tooltips || {};
  var html = '';

  // ── Próximos pagamentos (announced, not yet paid) ──
  if (upcoming.length) {
    html += '<div class="prov-upcoming"><div class="reg-title">Próximos Pagamentos</div><div class="prov-upcoming-grid">';
    upcoming.forEach(function(e) {
      html += '<div class="prov-upcoming-item">' + provBadge(e, tips) +
              '<div class="prov-upcoming-date">' + fmtDate(e.pay_date) + '</div>' +
              '<div class="prov-upcoming-val">' + provFmtRate(e.rate) + '</div>' +
              (e.related_to ? '<div class="prov-upcoming-rel">' + esc(e.related_to) + '</div>' : '') +
              '</div>';
    });
    html += '</div></div>';
  }

  // ── Filtros: type pills + year select ──
  // [v1.6 fix1] Pills render with the prov-pill class only — they used to
  // carry subtab-btn, whose styles are scoped to .subtab-nav containers, so
  // the buttons fell back to the browser default (white bg / black text).
  var counts = data.counts || {}, labels = data.type_labels || {};
  html += '<div class="prov-filters"><div class="prov-pills">';
  html += '<button class="prov-pill' + (st.type === 'all' ? ' active' : '') + '" data-prov-type="all">Todos (' + evs.length + ')</button>';
  Object.keys(counts).forEach(function(k) {
    html += '<button class="prov-pill' + (st.type === k ? ' active' : '') +
            '" data-prov-type="' + esc(k) + '">' + esc(labels[k] || k) + ' (' + counts[k] + ')</button>';
  });
  html += '</div><select class="prov-year" data-prov-year>' + provYearOptions(data, st.year) + '</select></div>';

  // ── Main table ──
  html += '<div class="val-section prov-table-wrap"><table class="val-table prov-table"><thead><tr>' +
          provHeadHtml(panel) + '</tr></thead><tbody>' + provRowsHtml(panel) + '</tbody></table>' +
          '<div class="val-note">' + evs.length + ' evento(s) · ' + provFmtRate(data.total_paid) +
          ' por ação no total · primeiro em ' + fmtDate(data.first_date) + '</div></div>';

  // ── Corporate actions (bonificações / desdobramentos / grupamentos) ──
  var actions = data.actions || [];
  if (actions.length) {
    html += '<div class="val-section"><div class="reg-title">Bonificações, Desdobramentos e Grupamentos</div>' +
            '<table class="val-table prov-table"><thead><tr><th>Data Ex</th><th>Aprovação</th><th class="th-ctr">Tipo</th><th class="th-num">Fator</th><th>ISIN Emitido</th></tr></thead><tbody>';
    actions.forEach(function(a) {
      // [v1.28.6 fix 1] Eventos badges — the user's eventos_proventos.png
      // set (dark solid + white text: Desdobramento green, Bonificação
      // blue, Grupamento red, …), the color riding the payload.
      var lc = a.label_color;
      var labelHtml = (lc && lc.bg)
        ? '<span class="ev-badge" style="background:' + safeColor(lc.bg) +
          ';color:' + safeColor(lc.color || '#fff') + '">' + esc(a.label || '—') + '</span>'
        : esc(a.label || '—');
      html += '<tr><td>' + (a.ex_date ? fmtDate(a.ex_date) : '<span class="muted">—</span>') + '</td>' +
              '<td>' + (a.approved_on ? fmtDate(a.approved_on) : '<span class="muted">—</span>') + '</td>' +
              '<td>' + labelHtml + '</td>' +
              '<td class="val-val">' + (a.factor !== null && a.factor !== undefined ? esc(String(a.factor).replace('.', ',')) : '—') + '</td>' +
              '<td>' + esc(a.asset_issued || '—') + '</td></tr>';
    });
    html += '</tbody></table><div class="val-desc">Fatores conforme divulgado pela B3 (percentual sobre a posição: 100 = desdobramento que dobra, 33,33 = bonificação de ~33%, 0,01 = grupamento 100→1).</div></div>';
  }

  // ── Subscriptions ──
  var subs = data.subscriptions || [];
  if (subs.length) {
    html += '<div class="val-section"><div class="reg-title">Subscrições</div>' +
            '<table class="val-table prov-table"><thead><tr><th>Data Ex</th><th>Aprovação</th><th class="th-num">Percentual</th><th class="th-num">Preço/Unit</th><th>Data Limite</th><th>Período</th></tr></thead><tbody>';
    subs.forEach(function(s) {
      html += '<tr><td>' + (s.ex_date ? fmtDate(s.ex_date) : '<span class="muted">—</span>') + '</td>' +
              '<td>' + (s.approved_on ? fmtDate(s.approved_on) : '<span class="muted">—</span>') + '</td>' +
              '<td class="val-val">' + (s.percentage !== null && s.percentage !== undefined ? esc(String(s.percentage).replace('.', ',')) + '%' : '—') + '</td>' +
              '<td class="val-val">' + (s.price_unit !== null && s.price_unit !== undefined ? fmtBRL(s.price_unit) : '—') + '</td>' +
              '<td>' + (s.subscription_date ? fmtDate(s.subscription_date) : '<span class="muted">—</span>') + '</td>' +
              '<td>' + esc(s.trading_period || '—') + '</td></tr>';
    });
    html += '</tbody></table></div>';
  }

  panel.innerHTML = html;
  initProvHistoricoControls(panel);
}

// One delegated click + change listener per panel handles every control
// (type pills, th sorting, year select) — controls are re-rendered with
// the panel, so listeners live on the panel itself, not the nodes.
function initProvHistoricoControls(panel) {
  if (panel._provControls) return;
  panel._provControls = true;
  panel.addEventListener('click', function(e) {
    var t = e.target;
    if (!t || !t.closest) return;
    var pill = t.closest('[data-prov-type]');
    if (pill) {
      panel._provState.type = pill.getAttribute('data-prov-type');
      renderProvHistorico(panel, panel._provData);
      return;
    }
    var th = t.closest('th[data-prov-sort]');
    if (th) {
      var k = th.getAttribute('data-prov-sort');
      var st = panel._provState;
      if (st.sortKey === k) { st.sortDir = -st.sortDir; }
      else { st.sortKey = k; st.sortDir = -1; }
      // [v2.0.12] the sort ride survives the pane re-render.
      provSaveSort(panel, st);
      renderProvHistorico(panel, panel._provData);
    }
  });
  panel.addEventListener('change', function(e) {
    var t = e.target;
    if (!t || !t.closest) return;
    var sel = t.closest('[data-prov-year]');
    if (sel) {
      panel._provState.year = sel.value;
      renderProvHistorico(panel, panel._provData);
    }
  });
}

// ── Auto-init after HTMX settle ──
// ── Lazy subtab loaders [WebUI v1.5] ─────────────────────────────────────
// Only the ACTIVE subtab fetches on tab open; the others fetch on first
// click (the old afterSettle hook fired ALL fetches eagerly — 5 parallel
// 10-year OHLCV computations, 4 of them for panels nobody opened).
window.loadPrecoSubtab = function(sub) {
  var el = document.getElementById('tab-' + sub);
  if (!el || el._loaded) return;
  var t = el.getAttribute('data-ticker');
  if (!t) return;
  el._loaded = true;
  var fns = { cotacao: initPrecoTab, indicadores: initIndicadoresTab,
              volatilidade: initVolatilidadeTab, volume: initVolumeTab,
              fibonacci: initFibonacciTab };
  if (fns[sub]) fns[sub](t);
};

window.loadFinSubtab = function(sub) {
  // [v2.0.14] THREE subtabs — visao_geral/demonstracoes (custom
  // renderers) + red_flags (the generic /sections/ adapter — the
  // user's ask: the Red Flags Contábeis table split into its own tab).
  if (sub === 'red_flags') {
    var rfPanel = document.getElementById('tab-fin-red-flags');
    if (!rfPanel || rfPanel._loaded || rfPanel._loading) return;
    var rfTicker = rfPanel.getAttribute('data-ticker');
    if (!rfTicker) return;
    rfPanel._loading = true;
    var rfGen = (rfPanel._gen = (rfPanel._gen || 0) + 1);
    fetch('/api/webui/company/' + encodeURIComponent(rfTicker) +
          '/sections/financials:red_flags?_t=' + Date.now())
      .then(function(r) { return r.json(); })
      .then(function(data) {
        rfPanel._loading = false;
        if (rfGen !== (rfPanel._gen || 0)) return;
        if (data && data._error) {
          rfPanel.innerHTML = '<div class="error">Erro: ' +
            esc(data._error) + '</div>';
          return;
        }
        rfPanel._loaded = true;
        // The generic renderer — the loadProvSubtab generic shape
        // (KPI cards + sections + charts) with the 🛰️ cache-note line.
        rfPanel._valChartCfgs = {};
        var html = '';
        if (data.cache_note) html += '<div class="payload-note">⚡ ' +
          esc(data.cache_note) + '</div>';
        if (data.kpis && data.kpis.length) html += valKpisHtml(data.kpis);
        html += valSectionsHtml(data.sections || [], rfPanel);
        rfPanel.innerHTML = html || '<div class="loading">Sem dados</div>';
        mountValCharts(rfPanel);
      })
      .catch(function(err) {
        if (rfGen !== (rfPanel._gen || 0)) return;
        rfPanel._loading = false;
        rfPanel.innerHTML = '<div class="error">Erro: ' +
          esc(err.message) + '</div>';
      });
    return;
  }
  var el = document.getElementById(sub === 'visao_geral' ? 'tab-fin-visao-geral' : 'tab-fin-demonstracoes');
  if (!el || el._loaded) return;
  var t = el.getAttribute('data-ticker');
  if (!t) return;
  el._loaded = true;
  if (sub === 'visao_geral') initFinVisaoGeral(t); else initFinDemonstracoes(t);
};

// ── Sync page: native EventSource live log [WebUI v1.5] ─────────────────
// The old markup used hx-ext="sse" — but the HTMX SSE extension was never
// vendored, so the live log never received a single event. Native
// EventSource needs no extension and auto-reconnects.
function initSyncPage() {
  var log = document.getElementById('sync-log');
  if (!log || log._esObj) return;
  var url = log.getAttribute('data-sync-stream');
  if (!url || typeof EventSource === 'undefined') return;
  log.innerHTML = '';
  var es = new EventSource(url);
  // [WebUI 2.0] the guard IS the connection: the EventSource lives on
  // the element so closeSyncStreamsIn (the beforeCleanupElement walk)
  // can close it when the no-reload tab navigation removes the page —
  // every visit used to leak one more SSE connection.
  log._esObj = es;
  es.onmessage = function(evt) {
    try { appendSyncLog(log, JSON.parse(evt.data)); } catch (e) { /* ignore */ }
  };
  es.onerror = function() { /* EventSource auto-reconnects (retry: 3000) */ };
}

function appendSyncLog(log, d) {
  var placeholder = log.querySelector('.loading');
  if (placeholder) placeholder.remove();
  var ev = d.event || 'sync';
  var msgs = { 'sync.started': 'sincronização iniciada',
               'sync.completed': 'sincronização concluída',
               'sync.failed': 'sincronização FALHOU' };
  var line = document.createElement('div');
  line.className = 'sync-line sync-ev-' + ev.replace('.', '-');
  var ts = new Date().toLocaleTimeString('pt-BR');
  // [v1.5 fix1] Events may carry a ready-made message (bulk per-ticker
  // progress: "PETR4: ok (12/380)") — prefer it over the generic labels.
  if (d.message) {
    line.textContent = '[' + ts + '] ' + (d.source ? d.source + ': ' : '') + d.message;
  } else {
    line.textContent = '[' + ts + '] ' + (d.source || d.job_id || '') +
                       ': ' + (msgs[ev] || ev) + (d.status ? ' (' + d.status + ')' : '');
  }
  log.appendChild(line);
  log.scrollTop = log.scrollHeight;
  // Refresh the freshness table right after a job finishes.
  if ((ev === 'sync.completed' || ev === 'sync.failed') && typeof htmx !== 'undefined') {
    var st = document.getElementById('sync-status');
    if (st) htmx.ajax('GET', '/api/webui/sync/status', '#sync-status');
  }
}

// ── Sync buttons: delegated POST (partial renders them on both the Sync
// page and the Dashboard ribbon) ─────────────────────────────────────────
function initSyncButtons() {
  document.body.addEventListener('click', function(e) {
    // [v1.7] Pre-flight "Verificar novamente" — re-run the diagnostics
    // panel via HTMX (the button lives INSIDE the swapped panel, so the
    // listener must be delegated like the sync buttons).
    var rerun = e.target && e.target.closest ? e.target.closest('.pf-rerun') : null;
    if (rerun) {
      var host = document.getElementById('preflight-panel');
      if (host && typeof htmx !== 'undefined') {
        host.innerHTML = '<div class="loading">Executando diagnóstico…</div>';
        htmx.ajax('GET', '/api/webui/preflight/panel', '#preflight-panel');
      }
      return;
    }
    // [v1.5 fix1] "Sincronizar tudo" — one POST, stale sources only.
    // [v2.0.10] data-force rides the "Forçar sincronização" twin — the
    // same POST with ?force=1 syncs EVERY source regardless of the
    // freshness window (the user's ask: the 24h limit kept answering
    // "Tudo atualizado" right after a sync with no way to re-run).
    var allBtn = e.target && e.target.closest ? e.target.closest('.sync-all-btn') : null;
    if (allBtn) {
      if (allBtn.disabled) return;
      var forcedAll = allBtn.getAttribute('data-force') === '1';
      var runSyncAll = function() {
        allBtn.disabled = true;
        var origAll = allBtn.textContent;
        allBtn.textContent = 'Sincronizando…';
        fetch('/api/webui/sync/all' + (forcedAll ? '?force=1' : ''), { method: 'POST' })
          .then(function(r) { return r.json(); })
          .then(function(res) {
            if (res && res._error) { allBtn.textContent = 'Erro'; return; }
            var n = res && res.started ? res.started.length : 0;
            allBtn.textContent = n > 0
              ? 'Iniciado (' + n + ' fonte' + (n > 1 ? 's' : '') + ')'
              : 'Tudo atualizado';
            setTimeout(function() { try { allBtn.disabled = false; allBtn.textContent = origAll; } catch (err) { /* noop */ } }, 30000);
          })
          .catch(function() { allBtn.disabled = false; allBtn.textContent = origAll; });
      };
      // [v2.0.11] The FORCE twin asks first (mistral's #4): it re-downloads
      // EVERY source regardless of the freshness window — a multi-minute
      // full re-sync on a metered connection deserves one confirm (the
      // normal "Sincronizar tudo" runs unasked, as always). The sync page
      // has no styled dialog of its own (the carteira's lives in its
      // template) — the native confirm carries it.
      if (forcedAll && !window.confirm(
          'Forçar sincronização: baixar TODAS as fontes agora, mesmo as ' +
          'já atualizadas (ignora o limite de horas)?\n\n' +
          'Uma sincronização completa pode levar vários minutos.')) {
        return;
      }
      runSyncAll();
      return;
    }
    var btn = e.target && e.target.closest ? e.target.closest('.sync-btn') : null;
    if (!btn) return;
    var source = btn.getAttribute('data-source');
    if (!source || btn.disabled) return;
    btn.disabled = true;
    var original = btn.textContent;
    btn.textContent = 'Sincronizando…';
    fetch('/api/webui/sync/' + encodeURIComponent(source), { method: 'POST' })
      .then(function(r) { return r.json(); })
      .then(function(job) {
        if (job && job._error) { btn.textContent = 'Erro'; return; }
        btn.textContent = job && job.already_running ? 'Em andamento' : 'Iniciado';
        // The 30s HTMX refresh re-renders the table (fresh buttons); this
        // timeout is just a safety net if the page sits idle.
        setTimeout(function() { try { btn.disabled = false; btn.textContent = original; } catch (err) { /* noop */ } }, 30000);
      })
      .catch(function() { btn.disabled = false; btn.textContent = original; });
  });
}

// ── System log drawer (the 📜 top-bar button — every page) [v1.20] ────────
// The terminal tail made visible in-app. While the drawer is OPEN the feed
// is the SSE stream (GET /api/webui/logs/stream: one "snapshot" event with
// the whole ring buffer, then ~1s "logs" batches). While CLOSED it degrades
// to a lightweight 15s poll of /api/webui/logs?after=<id> — enough to keep
// the unseen-ERROR badge counting without holding a stream per page.
var SYSLOG_MAX_DOM = 500;

function initSyslogDrawer() {
  var drawer = document.getElementById('syslog-drawer');
  if (!drawer || drawer._booted) return;
  drawer._booted = true;

  var toggle = document.getElementById('syslog-toggle');
  var scrim = document.getElementById('syslog-scrim');
  var list = document.getElementById('syslog-list');
  var badge = document.getElementById('syslog-badge');
  var stateDot = document.getElementById('syslog-state');
  var pauseBtn = document.getElementById('syslog-pause');
  var clearBtn = document.getElementById('syslog-clear');
  var closeBtn = document.getElementById('syslog-close');
  var countEl = document.getElementById('syslog-count');
  var jumpBtn = document.getElementById('syslog-jump');
  var filters = document.getElementById('syslog-filters');

  var es = null;            // EventSource — only while open
  var pollTimer = null;     // setInterval handle — only while closed
  var entries = [];         // {id, ts, level, source, message}
  var lastId = 0;           // newest id ingested (poll anchor + SSE dedupe)
  var domId = 0;            // newest id rendered in the DOM
  var paused = false;
  var pinned = true;        // auto-scroll while the user is at the bottom
  var unseenErrors = 0;

  function isOpen() { return drawer.classList.contains('open'); }

  function setLive(on) {
    if (stateDot) stateDot.className = 'syslog-state' + (on ? ' is-live' : '');
  }

  function updateBadge() {
    if (isOpen()) unseenErrors = 0;
    if (!badge) return;
    badge.hidden = unseenErrors === 0;
    badge.textContent = unseenErrors > 99 ? '99+' : String(unseenErrors);
  }

  function updateCount() {
    if (countEl) {
      countEl.textContent = entries.length + ' evento' + (entries.length === 1 ? '' : 's') +
                            (paused ? ' · pausado' : '');
    }
  }

  function entryLine(e) {
    var line = document.createElement('div');
    line.className = 'log-line log-' + e.level;
    // [v1.28.1] the source rides as a data attribute — the drawer's
    // HTTP/App filter pills are pure CSS over it.
    if (e.source) line.setAttribute('data-source', e.source);
    var ts = document.createElement('span'); ts.className = 'log-ts'; ts.textContent = e.ts;
    var src = document.createElement('span'); src.className = 'log-src'; src.textContent = e.source;
    var msg = document.createElement('span'); msg.className = 'log-msg'; msg.textContent = e.message;
    line.appendChild(ts); line.appendChild(src); line.appendChild(msg);
    return line;
  }

  function appendDom() {
    var fresh = [];
    for (var i = 0; i < entries.length; i++) {
      if (entries[i].id > domId) fresh.push(entries[i]);
    }
    if (!fresh.length) return;
    var emptyEl = list.querySelector('.syslog-empty');
    if (emptyEl) emptyEl.remove();
    var frag = document.createDocumentFragment();
    for (var j = 0; j < fresh.length; j++) frag.appendChild(entryLine(fresh[j]));
    list.appendChild(frag);
    domId = fresh[fresh.length - 1].id;
    while (list.children.length > SYSLOG_MAX_DOM) list.removeChild(list.firstChild);
    if (pinned) list.scrollTop = list.scrollHeight;
    else if (jumpBtn) jumpBtn.hidden = false;  // new lines below the fold
  }

  function forceRender() {
    domId = 0;
    list.innerHTML = '';
    if (!entries.length) {
      var empty = document.createElement('div');
      empty.className = 'syslog-empty';
      empty.textContent = 'Sem eventos ainda — navegue, sincronize ou altere configurações.';
      list.appendChild(empty);
    } else {
      appendDom();
    }
    updateCount();
  }

  function ingest(arr) {
    if (!arr || !arr.length) return;
    for (var i = 0; i < arr.length; i++) {
      var e = arr[i];
      if (e.id <= lastId) continue;  // dedupe (snapshot overlap)
      entries.push(e);
      if (e.level === 'error' && !isOpen()) unseenErrors++;
      lastId = e.id;
    }
    if (entries.length > SYSLOG_MAX_DOM * 4) entries = entries.slice(-SYSLOG_MAX_DOM * 2);
    updateBadge();
    if (isOpen()) {
      if (!paused) appendDom();
      updateCount();
    }
  }

  // ── feed: SSE while open, poll while closed ──
  function connect() {
    if (es || typeof EventSource === 'undefined') return;
    es = new EventSource('/api/webui/logs/stream');
    es.addEventListener('snapshot', function(evt) {
      try {
        var arr = JSON.parse(evt.data) || [];
        // The snapshot is authoritative — replace the local view.
        entries = arr.slice(-SYSLOG_MAX_DOM * 2);
        for (var i = 0; i < entries.length; i++) {
          if (entries[i].id > lastId) lastId = entries[i].id;
        }
        forceRender();
      } catch (err) { /* ignore */ }
    });
    es.addEventListener('logs', function(evt) {
      try { ingest(JSON.parse(evt.data)); } catch (err) { /* ignore */ }
    });
    es.onopen = function() { setLive(true); };
    es.onerror = function() { setLive(false); /* auto-reconnects (retry: 3000) */ };
  }

  function disconnect() {
    if (es) { try { es.close(); } catch (err) { /* noop */ } es = null; }
    setLive(false);
  }

  function startPolling() {
    if (pollTimer || es) return;
    pollTimer = setInterval(function() {
      fetch('/api/webui/logs?after=' + lastId)
        .then(function(r) { return r.json(); })
        .then(function(d) { ingest(d && d.entries); })
        .catch(function() { /* offline — the next tick retries */ });
    }, 15000);
  }

  function stopPolling() {
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  }

  // ── open/close ──
  // [v2.0.19] The page-scroll lock (the user's report: TWO scrollbars
  // — the drawer's own list scroll PLUS the page's, sitting side by
  // side on Windows' classic scrollbars, "makes it look odd and hard
  // to navigate"): while the drawer is open the page behind locks
  // (overflow:hidden + the scrollbar-width compensation, so nothing
  // shifts), leaving ONE scrollbar — the log's own.
  function lockPageScroll() {
    var de = document.documentElement;
    if (de._logScrollLocked) return;
    var sw = window.innerWidth - de.clientWidth;
    de._logScrollLocked = true;
    de._logPrevPad = de.style.paddingRight || '';
    de.style.paddingRight = (sw > 0 ? sw + 'px' : '');
    document.body.style.overflow = 'hidden';
  }

  function unlockPageScroll() {
    var de = document.documentElement;
    if (!de._logScrollLocked) return;
    de._logScrollLocked = false;
    de.style.paddingRight = de._logPrevPad || '';
    document.body.style.overflow = '';
  }

  function openDrawer() {
    drawer.classList.add('open');
    scrim.hidden = false;
    unseenErrors = 0;
    pinned = true;
    if (jumpBtn) jumpBtn.hidden = true;
    updateBadge();
    stopPolling();
    connect();
    lockPageScroll();
    // The snapshot handler force-renders + scrolls; if SSE is unavailable
    // (very old browser) the already-polled entries still render:
    forceRender();
  }

  function closeDrawer() {
    drawer.classList.remove('open');
    scrim.hidden = true;
    disconnect();
    startPolling();
    unlockPageScroll();
  }

  if (toggle) toggle.addEventListener('click', function() { isOpen() ? closeDrawer() : openDrawer(); });
  if (closeBtn) closeBtn.addEventListener('click', closeDrawer);
  if (scrim) scrim.addEventListener('click', closeDrawer);
  document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape' && isOpen()) closeDrawer();
  });

  // ── pause / clear ──
  if (pauseBtn) {
    pauseBtn.addEventListener('click', function() {
      paused = !paused;
      pauseBtn.textContent = paused ? '▶' : '⏸';
      pauseBtn.classList.toggle('is-paused', paused);
      if (!paused) { pinned = true; forceRender(); }
      updateCount();
    });
  }
  if (clearBtn) {
    clearBtn.addEventListener('click', function() {
      entries = [];  // visual only — the anchor stays, so the server's
                      // ring buffer history is not re-counted as "new"
      forceRender();
      updateBadge();
    });
  }

  // ── filters (CSS-driven: the list's data-filter attribute hides levels) ──
  if (filters) {
    filters.addEventListener('click', function(e) {
      var pill = e.target && e.target.closest ? e.target.closest('.syslog-pill') : null;
      if (!pill) return;
      filters.querySelectorAll('.syslog-pill').forEach(function(p) { p.classList.remove('is-active'); });
      pill.classList.add('is-active');
      list.setAttribute('data-filter', pill.getAttribute('data-filter') || 'all');
      pinned = true;
      forceRender();
    });
  }

  // ── auto-scroll: pinned while at the bottom, jump pill while scrolled up ──
  list.addEventListener('scroll', function() {
    pinned = (list.scrollTop + list.clientHeight >= list.scrollHeight - 40);
    if (pinned && jumpBtn) jumpBtn.hidden = true;
  });
  if (jumpBtn) {
    jumpBtn.addEventListener('click', function() {
      pinned = true;
      list.scrollTop = list.scrollHeight;
      jumpBtn.hidden = true;
    });
  }

  // Start closed: badge-only polling (15s, anchored on the first response).
  startPolling();
}

// ── Settings page (schema-driven form) [v1.20] ────────────────────────────
// The form renders itself from GET /api/webui/settings (the SCHEMA in
// webui/services/settings.py — adding a setting = one dict entry there).
// One control per type: bool → toggle, number → input + unit, select →
// dropdown. Dirty keys are tracked client-side; Save PUTs ONLY the patch.
// ui.theme / ui.locale are saved server-side via Set-Cookie — the client
// reloads so the whole shell (data-theme, FOUC script, locale) applies.
// [WebUI 2.0] THE SD.NEXT SETTINGS CHROME (their ui/settings.ts, ported):
// - the SEARCH box filters rows live and hides empty sections (their
//   doSettingsSearch: 250ms debounce, show-all-first, match on the
//   label + help + key);
// - the SECTION PILLS jump to each section (their openSettingsSection:
//   click the section's button, scrollIntoView smooth) and carry the
//   dirty dot (their markIfModified aggregates the unsaved changes on
//   the section's tab-nav indicator);
// - the edited ROW lights up until saved/discarded (their 'changed'
//   class — the savebar's unsaved count was already ours; the per-row
//   + per-section indicators make it visible where it happens).
function _settingsSecId(name) {
  return 'settings-sec-' + String(name || '').toLowerCase()
    .normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
}

function initSettingsPage() {
  var root = document.getElementById('settings-root');
  if (!root || root._booted) return;
  root._booted = true;

  var search = document.getElementById('settings-search');
  var pills = document.getElementById('settings-pills');
  var noMatch = document.getElementById('settings-no-match');

  var state = { sections: [], values: {}, serverValues: {}, dirty: {} };

  function controlHtml(s) {
    var v = state.values[s.key];
    if (s.type === 'bool') {
      return '<label class="toggle"><input type="checkbox" data-key="' + s.key + '"' +
             (v ? ' checked' : '') + '><span class="toggle-track"></span></label>';
    }
    if (s.type === 'number') {
      return '<input type="number" class="set-input" data-key="' + s.key +
             '" value="' + v + '" min="' + (s.min || 0) + '" max="' + (s.max || 9999) + '" step="1">' +
             (s.unit ? '<span class="set-unit">' + esc(s.unit) + '</span>' : '');
    }
    if (s.type === 'select') {
      var opts = (s.options || []).map(function(o) {
        return '<option value="' + esc(o.value) + '"' + (o.value === v ? ' selected' : '') + '>' +
               esc(o.label) + '</option>';
      }).join('');
      return '<select class="set-select" data-key="' + s.key + '">' + opts + '</select>';
    }
    // [v2.1.13] THE MARKET-RULES editor — a list of {metric, op, value}
    // rules (the Painel's 🌐 Alertas de mercado card): the saved rules
    // as removable chips + one add-row (metric select + op select +
    // value input + the ➕ button). The add/remove writes the setting's
    // whole array (data-rules-key) — the generic [data-key] listeners
    // never see these sub-controls (they carry no data-key).
    if (s.type === 'rules') {
      var METRICS = [
        ['ipca_12m', 'IPCA 12m (%)'], ['igpm_12m', 'IGP-M 12m (%)'],
        ['selic_aa', 'Selic (a.a. %)'], ['meta_selic', 'Meta Selic (%)'],
        ['cdi_aa', 'CDI (a.a. %)'], ['usd_brl', 'USD/BRL (R$)'],
        ['eur_brl', 'EUR/BRL (R$)'], ['quote:BOVA11', 'BOVA11 (cotação)'],
        ['quote:SMAL11', 'SMAL11 (cotação)'], ['quote:IVVB11', 'IVVB11 (cotação)'],
        ['quote:__other__', 'Outro ticker…']];
      var OPS = [
        ['>', 'acima de'], ['>=', 'acima de ou igual a'],
        ['<', 'abaixo de'], ['<=', 'abaixo de ou igual a'],
        ['changed', 'mudou (vs anterior)'], ['rose', 'subiu % ou mais'],
        ['fell', 'caiu % ou mais']];
      var rules = Array.isArray(v) ? v : [];
      var hR = '<div class="rules-editor" data-rules-key="' + esc(s.key) + '">' +
        '<div class="rules-list">' +
        (rules.length ? rules.map(function(r, i) {
          // [v2.1.13.1] a quote:* rule outside the three ETFs reads as
          // "PETR4 (cotação)", not the raw key
          var _hit = METRICS.filter(function(m) { return m[0] === r.metric; })[0];
          var mLabel = _hit ? _hit[1] :
            (String(r.metric).indexOf('quote:') === 0
              ? String(r.metric).slice(6) + ' (cotação)' : r.metric);
          var oLabel = (OPS.filter(function(o) { return o[0] === r.op; })[0] || [r.op, r.op])[1];
          var vTxt = (r.value != null ? ' ' + String(r.value).replace('.', ',') : '');
          return '<span class="rule-chip" data-rule-idx="' + i + '">' +
            esc(mLabel + ' ' + oLabel + vTxt) +
            ' <button type="button" class="rule-del" data-rule-idx="' + i +
            '" title="Remover esta regra" aria-label="Remover regra ' + (i + 1) + '">✕</button></span>';
        }).join('') : '<span class="muted rules-empty">Nenhuma regra — adicione abaixo.</span>') +
        '</div><div class="rules-add">' +
        '<select class="set-select rule-metric" aria-label="Métrica">' +
        METRICS.map(function(m) { return '<option value="' + esc(m[0]) + '">' + esc(m[1]) + '</option>'; }).join('') +
        '</select><select class="set-select rule-op" aria-label="Condição">' +
        OPS.map(function(o) { return '<option value="' + esc(o[0]) + '">' + esc(o[1]) + '</option>'; }).join('') +
        '</select><input type="text" class="set-input rule-value" inputmode="decimal"' +
        ' placeholder="valor" aria-label="Valor" style="max-width:110px">' +
        // [v2.1.13.1] openai P2 — THE "OUTRO TICKER" CONTROL: the hint
        // promised quote:PETR4 but no control could type it (the editor
        // only offered the three ETFs). Selecting the special option
        // reveals the ticker input; the add builds quote:TICKER itself.
        '<input type="text" class="set-input rule-ticker" hidden' +
        ' placeholder="TICKER (ex.: PETR4)" aria-label="Ticker" style="max-width:120px"' +
        ' maxlength="12">' +
        '<button type="button" class="settings-btn rule-add-btn">➕ Adicionar</button>' +
        '</div><div class="rules-hint muted">Valor em % para subiu/caiu (3 = 3%). Cotações de QUALQUER papel: escolha "Outro ticker…" e digite (ex.: PETR4, VALE3, MSFT34).</div>' +
        '</div>';
      return hR;
    }
    // [v2.1.0] THE GRID LAYOUT fallback editor — one line per widget
    // ("id,seção,linha,coluna,tamanho"); the ⚙️ Gerenciar Painel box and
    // the grid's own drag are the primary editors.
    if (s.type === 'layout') {
      var lines = (Array.isArray(v) ? v : []).map(function(e) {
        return [e.id, e.section, e.row, e.col, e.width].join(',');
      });
      return '<textarea class="set-input set-layout-input" data-key="' + s.key +
             '" rows="' + Math.max(3, Math.min(14, lines.length + 1)) +
             '" spellcheck="false">' + esc(lines.join('\n')) + '</textarea>';
    }
    return '<input type="text" class="set-input" data-key="' + s.key + '" value="' + esc(String(v)) + '">';
  }

  // row: the dirty flag rides the row element + the search haystack rides
  // data-search (label + help + key — the fields a user would grep for).
  function rowHtml(s) {
    return '<div class="setting-row' + (state.dirty[s.key] ? ' is-dirty' : '') +
           '" data-key="' + esc(s.key) + '" data-search="' +
           esc((s.label + ' ' + (s.help || '') + ' ' + s.key).toLowerCase()) + '">' +
             '<div class="setting-label">' +
               '<span class="setting-name">' + esc(s.label) + '</span>' +
               (s.help ? '<span class="setting-help">' + esc(s.help) + '</span>' : '') +
             '</div>' +
             '<div class="setting-control">' + controlHtml(s) + '</div>' +
           '</div>';
  }

  function render() {
    var html = state.sections.map(function(sec) {
      var rows = sec.settings.map(rowHtml).join('');
      return '<div class="settings-section" id="' + _settingsSecId(sec.name) + '">' +
             '<h3>' + esc(sec.name) + '</h3>' + rows + '</div>';
    }).join('');
    html += '<div class="settings-savebar" id="settings-savebar">' +
              '<span class="settings-msg" id="settings-msg"></span>' +
              '<button class="settings-btn" id="settings-reset">Descartar</button>' +
              '<button class="settings-btn primary" id="settings-save" disabled>Salvar</button>' +
            '</div>';
    root.innerHTML = html;
    renderPills();
    applyFilter(true);
    wire();
    updateBar();
  }

  // the section pills — one per schema section, click scrolls to it
  // (openSettingsSection); the dirty dot mirrors the section's unsaved
  // changes (the tab-nav modification indicator).
  function renderPills() {
    if (!pills) return;
    pills.innerHTML = state.sections.map(function(sec) {
      return '<button type="button" class="settings-pill" data-sec="' +
             _settingsSecId(sec.name) + '">' + esc(sec.name) + '</button>';
    }).join('');
    pills.hidden = !state.sections.length;
    Array.prototype.forEach.call(pills.querySelectorAll('.settings-pill'), function(btn) {
      btn.addEventListener('click', function() {
        var el = document.getElementById(btn.getAttribute('data-sec'));
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
        Array.prototype.forEach.call(pills.querySelectorAll('.settings-pill'), function(b) {
          b.classList.remove('is-active');
        });
        btn.classList.add('is-active');
      });
    });
    updatePillDirty();
  }

  function updatePillDirty() {
    if (!pills) return;
    Array.prototype.forEach.call(pills.querySelectorAll('.settings-pill'), function(btn) {
      var sec = document.getElementById(btn.getAttribute('data-sec'));
      var has = false;
      if (sec) {
        Array.prototype.forEach.call(sec.querySelectorAll('.setting-row'), function(row) {
          if (state.dirty[row.getAttribute('data-key')]) has = true;
        });
      }
      btn.classList.toggle('has-dirty', has);
    });
  }

  // the search filter (doSettingsSearch: show all first, hide the
  // non-matching rows, hide the empty sections, the no-match line when
  // nothing survives). ``force`` re-runs after a render.
  var filterTimer = null;
  var lastFilter = null;
  function applyFilter(force) {
    var q = search && search.value ? search.value.trim().toLowerCase() : '';
    if (!force && q === lastFilter) return;
    lastFilter = q;
    var any = false;
    Array.prototype.forEach.call(root.querySelectorAll('.settings-section'), function(sec) {
      var vis = 0;
      Array.prototype.forEach.call(sec.querySelectorAll('.setting-row'), function(row) {
        var on = !q || (row.getAttribute('data-search') || '').indexOf(q) >= 0;
        row.style.display = on ? '' : 'none';
        if (on) vis++;
      });
      sec.style.display = vis ? '' : 'none';
      if (vis) any = true;
    });
    if (noMatch) noMatch.hidden = any;
    var bar = document.getElementById('settings-savebar');
    if (bar) bar.style.display = any ? '' : 'none';
  }

  function wire() {
    function onEdit() {
      var key = this.getAttribute('data-key');
      if (!key) return;
      state.values[key] = this.type === 'checkbox' ? this.checked : this.value;
      state.dirty[key] = true;
      // [WebUI 2.0] the row lights up + the section pill grows its dot
      // (markIfModified's 'changed' class + the tab-nav indicator).
      var row = this.closest ? this.closest('.setting-row') : null;
      if (row) row.classList.add('is-dirty');
      updatePillDirty();
      updateBar();
    }
    // [v2.0.10] FIX (the user's "settings save isn't saving"): the
    // selector used to be '[data-key]' — but the ROW divs also carry
    // data-key, so input/change listeners landed on them too. Every edit
    // then ran onEdit TWICE: once on the control (this.value = the typed
    // value) and once on the row DIV as the event bubbled (a div has no
    // .value → undefined) — the LAST write won, state.values[key] became
    // undefined, JSON.stringify() dropped the key and the PUT shipped an
    // EMPTY {} body → 400 "Corpo inválido" → nothing ever saved. The
    // selector now matches ONLY the form controls (input/select/textarea
    // carrying data-key), never the row wrappers.
    root.querySelectorAll('input[data-key], select[data-key], textarea[data-key]').forEach(function(el) {
      el.addEventListener('input', onEdit);
      el.addEventListener('change', onEdit);
    });
    // [v2.1.13] THE RULES EDITOR's own events — the add button reads the
    // three sub-controls, the ✕ chips remove by index; both write the
    // WHOLE rules array to the setting's state + mark it dirty (a
    // re-render refreshes the chips). The sub-controls carry NO
    // data-key — the generic listeners never see them.
    root.querySelectorAll('.rules-editor').forEach(function(ed) {
      var key = ed.getAttribute('data-rules-key');
      function setRules(arr) {
        state.values[key] = arr;
        state.dirty[key] = true;
        render();
        var fresh = root.querySelector('.rules-editor[data-rules-key="' + key + '"]');
        if (fresh) {
          var rrow = fresh.closest('.setting-row');
          if (rrow) rrow.classList.add('is-dirty');
          fresh.scrollIntoView({ block: 'nearest' });
        }
      }
      var addBtn = ed.querySelector('.rule-add-btn');
      // [v2.1.13.1] openai P2 — the "Outro ticker" reveal: the special
      // option shows/hides the ticker input on change.
      var mSelEl = ed.querySelector('.rule-metric');
      var tIn = ed.querySelector('.rule-ticker');
      function _tkReveal() {
        if (!mSelEl || !tIn) return;
        tIn.hidden = mSelEl.value !== 'quote:__other__';
      }
      if (mSelEl) mSelEl.addEventListener('change', _tkReveal);
      if (tIn) tIn.addEventListener('input', function() {
        tIn.classList.remove('set-input-err');
      });
      if (addBtn) addBtn.addEventListener('click', function() {
        var mSel = ed.querySelector('.rule-metric');
        var oSel = ed.querySelector('.rule-op');
        var vIn = ed.querySelector('.rule-value');
        var metric = mSel ? mSel.value : '';
        var op = oSel ? oSel.value : '';
        // the special option resolves to quote:TICKER (uppercase, the
        // B3 pattern — the honest inline refusal on a bad ticker)
        if (metric === 'quote:__other__') {
          var tk = (tIn ? String(tIn.value || '') : '').trim().toUpperCase();
          if (!/^[A-Z][A-Z0-9]{3,5}\d{1,2}[A-Z]?$/.test(tk)) {
            if (tIn) { tIn.classList.add('set-input-err'); tIn.focus(); }
            return;
          }
          metric = 'quote:' + tk;
        }
        var vRaw = vIn ? String(vIn.value || '').trim().replace(',', '.') : '';
        var hasV = vRaw !== '' && isFinite(parseFloat(vRaw));
        // comparisons need a value — the honest inline refusal
        if (['>', '>=', '<', '<='].indexOf(op) >= 0 && !hasV) {
          if (vIn) { vIn.classList.add('set-input-err'); vIn.focus(); }
          return;
        }
        var cur = Array.isArray(state.values[key]) ? state.values[key].slice() : [];
        var rule = { metric: metric, op: op };
        if (hasV) rule.value = parseFloat(vRaw);
        cur.push(rule);
        setRules(cur);
      });
      Array.prototype.forEach.call(ed.querySelectorAll('.rule-del'), function(btn) {
        btn.addEventListener('click', function() {
          var i = parseInt(btn.getAttribute('data-rule-idx'), 10);
          var cur = Array.isArray(state.values[key]) ? state.values[key].slice() : [];
          if (!isFinite(i) || i < 0 || i >= cur.length) return;
          cur.splice(i, 1);
          setRules(cur);
        });
      });
    });
    var save = document.getElementById('settings-save');
    var reset = document.getElementById('settings-reset');
    if (save) save.addEventListener('click', savePatch);
    if (reset) reset.addEventListener('click', function() {
      state.values = Object.assign({}, state.serverValues);
      state.dirty = {};
      render();
    });
    if (search) search.addEventListener('input', function() {
      clearTimeout(filterTimer);
      filterTimer = setTimeout(function() { applyFilter(); }, 250);
    });
  }

  function updateBar() {
    var save = document.getElementById('settings-save');
    var msg = document.getElementById('settings-msg');
    var n = Object.keys(state.dirty).length;
    if (save) save.disabled = n === 0;
    if (msg) {
      msg.className = 'settings-msg';
      msg.textContent = n > 0 ? n + ' alteração' + (n > 1 ? 'ões' : '') + ' sem salvar' : '';
    }
  }

  function clearDirtyMarks() {
    Array.prototype.forEach.call(root.querySelectorAll('.setting-row.is-dirty'), function(row) {
      row.classList.remove('is-dirty');
    });
    updatePillDirty();
  }

  function savePatch() {
    var save = document.getElementById('settings-save');
    var msg = document.getElementById('settings-msg');
    if (!save || save.disabled) return;
    var patch = {};
    Object.keys(state.dirty).forEach(function(k) { patch[k] = state.values[k]; });
    save.disabled = true;
    save.textContent = 'Salvando…';
    fetch('/api/webui/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    })
      .then(function(r) { return r.json().then(function(j) { return { ok: r.ok, j: j }; }); })
      .then(function(res) {
        if (!res.ok || !res.j || res.j._error) {
          var errs = res.j && res.j.errors
            ? Object.keys(res.j.errors).map(function(k) { return res.j.errors[k]; }).join(' · ')
            : (res.j && res.j._error) || 'Erro ao salvar';
          save.textContent = 'Salvar';
          save.disabled = false;
          if (msg) { msg.className = 'settings-msg is-error'; msg.textContent = errs; }
          return;
        }
        // [v2.0.11] Edits made WHILE the save was in flight survive
        // (openai 1.8): the old block cleared the WHOLE dirty map and
        // replaced state wholesale with the server response — a second
        // control edited during the request kept its on-screen value
        // but lost its dirty flag, so the next save silently skipped
        // it. The edited keys' CURRENT values are captured before the
        // server response lands, and only the keys that still hold the
        // SUBMITTED value clear their dirty flag.
        var newer = {};
        Object.keys(state.dirty).forEach(function(k) {
          if (state.values[k] !== patch[k]) newer[k] = state.values[k];
        });
        Object.keys(patch).forEach(function(k) {
          if (state.values[k] === patch[k]) delete state.dirty[k];
        });
        state.values = Object.assign({}, res.j.values, newer);
        state.serverValues = Object.assign({}, res.j.values);
        var applied = res.j.applied || [];
        // [WebUI 2.0] the saved rows/pills clear their dirty marks with
        // the bar (no re-render — the edit-in-place state survives).
        clearDirtyMarks();
        // [v2.0.11] rows still dirty (edited during the flight) keep
        // their marks — the bar above follows state.dirty.
        Array.prototype.forEach.call(
            root.querySelectorAll('.setting-row[data-key]'),
            function(row) {
              if (state.dirty[row.getAttribute('data-key')])
                row.classList.add('is-dirty');
            });
        updateBar();
        // [v2.0.9] ui.accent joins the reload set — the user's report:
        // "when i change theme i dont see any change in the page". The
        // accent rides base.html's <html data-accent> (rendered from
        // the cookie server-side), so WITHOUT a reload the cookie was
        // set but the page kept rendering the old accent — nothing
        // changed on screen. The reload applies it like ui.theme.
        if (applied.indexOf('ui.theme') >= 0 ||
            applied.indexOf('ui.locale') >= 0 ||
            applied.indexOf('ui.accent') >= 0) {
          save.textContent = 'Aplicando…';
          location.reload();
          return;
        }
        save.textContent = 'Salvo';
        updateBar();
        setTimeout(function() { save.textContent = 'Salvar'; }, 2500);
      })
      .catch(function() {
        save.disabled = false;
        save.textContent = 'Salvar';
        if (msg) { msg.className = 'settings-msg is-error'; msg.textContent = 'Erro de rede'; }
      });
  }

  fetch('/api/webui/settings')
    .then(function(r) { return r.json(); })
    .then(function(d) {
      state.sections = (d && d.sections) || [];
      state.values = Object.assign({}, (d && d.values) || {});
      state.serverValues = Object.assign({}, state.values);
      render();
    })
    .catch(function() {
      root.innerHTML = '<div class="error">Falha ao carregar as configurações.</div>';
    });
}

// ── Company page bootstrap [WebUI v1.5] ─────────────────────────────────
// Replaces the old inline <script> in company.html that interpolated the
// ticker into a JS string (and needed htmx.config.includeScriptTags=true
// to even run — that flag also disabled HTMX's script sandbox, so it's
// gone). #tab-content carries data-ticker + data-active-tab now.
// [WebUI 2.0.1] data-subtab joins them — the deep link's initial subtab
// (/webui/company/PETR4/valuation/fundamentos fetches the fragment with
// ?sub=fundamentals, so the partial renders fundamentals as the initial
// subtab). Also called from the afterSettle handler now: a no-reload
// main-tab arrival leaves a FRESH #tab-content element (no _booted), and
// the guard rides the element — not the process.
function initCompanyPage() {
  var tc = document.getElementById('tab-content');
  if (!tc || tc._booted) return;
  var ticker = tc.getAttribute('data-ticker');
  if (!ticker) return;
  tc._booted = true;
  var tab = tc.getAttribute('data-active-tab') || 'visao_geral';
  var sub = tc.getAttribute('data-subtab') || '';
  var url = '/api/webui/company/' + encodeURIComponent(ticker) +
            '/tab/' + encodeURIComponent(tab);
  if (sub) url += '?sub=' + encodeURIComponent(sub);
  if (typeof htmx !== 'undefined') {
    htmx.ajax('GET', url, '#tab-content');
  }
}

// ── Candlestick range bar: one delegated listener ────────────────────────
function initPriceRangeBar() {
  document.body.addEventListener('click', function(e) {
    var btn = e.target && e.target.closest ? e.target.closest('#price-range-bar .range-btn') : null;
    if (!btn) return;
    var bar = document.getElementById('price-range-bar');
    if (!bar) return;
    var ticker = bar.getAttribute('data-ticker');
    var range = btn.getAttribute('data-range');
    if (ticker && range) loadCandlestick(ticker, range);
  });
}

// ── [v1.7.1 fix2] Unified Anual/Trimestral pills — ONE delegated listener ─
// for ALL THREE cards: the DRE waterfall (.fin-wf-pills, data-wf-mode) and
// the Trajetória + Tendência pair (.fin-period-pills, data-fp-mode). Both
// pill groups drive the SAME tab._finPeriod state, so clicking Anual or
// Trimestral on ANY card switches the waterfall, the Trajetória chart and
// the Tendência table together (pure client-side, payloads cached on
// tab._finPeriod). v1.7.1/fix1 had two separate listeners/states — the
// waterfall pills ignored the other two cards and vice versa.
function initFinPeriodPills() {
  document.body.addEventListener('click', function(e) {
    var pill = e.target && e.target.closest
      ? e.target.closest('.fin-wf-pills .prov-pill, .fin-period-pills .prov-pill')
      : null;
    if (!pill || pill.classList.contains('active')) return;
    var mode = pill.getAttribute('data-fp-mode') || pill.getAttribute('data-wf-mode');
    if (!mode) return;
    var tab = pill.closest('#tab-fin-visao-geral');
    if (!tab || !tab._finPeriod) return;
    tab._finPeriod.mode = mode;
    syncFinPeriodPills(tab);
    renderFinWaterfall(tab);
    renderFinTrajChart(tab);
    renderFinTrendTable(tab);
  });
}

// ── Opções tab [WebUI v1.8] ────────────────────────────────────────────────
// 5 lazy subtabs (Visão Geral / Cadeia / Volume & Exercícios / Vol.
// Implícita / Posições) over the generic /sections/options:<sub> endpoint.
// Payloads are the v1.7 FLAT contract ({kpis, sections}) + two options-
// specific extra keys: `maturities` (future expiries) + `active_maturity`
// — when present, renderOptSubtab draws the maturity pill bar and pill
// clicks refetch with ?maturity=YYYY-MM-DD (server-side filter; the chain
// is too big to ship every expiry at once). Everything else renders
// through the SAME generic renderer as Valuation/Proventos (valKpisHtml +
// valSectionsHtml + mountValCharts).
window.loadOptSubtab = function(sub, maturity) {
  var panel = document.getElementById('tab-opt-' + sub);
  if (!panel) return;
  var ticker = panel.getAttribute('data-ticker');
  if (!ticker) return;
  if (panel._loading) return;
  // _loaded guard only applies to the initial lazy load — a maturity pill
  // click passes maturity explicitly and forces the refetch.
  if (panel._loaded && !maturity) return;
  panel._loading = true;
  var gen = (panel._gen = (panel._gen || 0) + 1);   // [v2.0.8] this flight's token
  var url = '/api/webui/company/' + encodeURIComponent(ticker) +
            '/sections/options:' + encodeURIComponent(sub);
  if (maturity) url += '?maturity=' + encodeURIComponent(maturity);
  fetch(url)
    .then(function(r) { return r.json(); })
    .then(function(data) {
      panel._loading = false;
      // [v2.0.8] (a) a superseded request renders nothing — the
      // watchdog's Tentar novamente (or a newer load on the same
      // pane) bumps _gen and this flight's token went stale; (b) a
      // structured _error payload does NOT mark the pane loaded
      // (the old code set _loaded before rendering, so a failed
      // source kept the pane 'loaded' forever and the retry was
      // refused — the external review round's finding).
      if (gen !== (panel._gen || 0)) return;
      if (data && data._error) {
        panel.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>';
        return;
      }
      panel._loaded = true;
      renderOptSubtab(sub, panel, data);
    })
    .catch(function(err) {
      // [v2.0.9] The flight token guards the REJECTION path too
      // (the external review round's P1: the v2.0.8 guard covered
      // success only — a superseded flight's late error could wipe
      // the newer render and re-freeze the pane state).
      if (gen !== (panel._gen || 0)) return;
      panel._loading = false;
      panel.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
};

function renderOptSubtab(sub, panel, data) {
  if (data._error) {
    panel.innerHTML = '<div class="error">' + esc(data._error) + '</div>';
    return;
  }
  panel._valChartCfgs = {};
  var html = '';
  if (data.kpis && data.kpis.length) html += valKpisHtml(data.kpis);
  if (data.maturities && data.maturities.length) {
    html += optMatBarHtml(data.maturities, data.active_maturity, sub);
  }
  html += valSectionsHtml(data.sections || [], panel);
  panel.innerHTML = html || '<div class="loading">Sem dados</div>';
  mountValCharts(panel);
}

// Maturity pill bar — "Vencimento: 18/09/26 · 16/10/26 …". Refetches the
// subtab server-side (chain/activity/iv are maturity-scoped; the others
// don't carry maturities in the payload, so no bar is drawn for them).
function optMatBarHtml(maturities, active, sub) {
  var h = '<div class="opt-mat-bar" data-opt-sub="' + esc(sub) + '">' +
          '<span class="opt-mat-label">Vencimento:</span>';
  (maturities || []).forEach(function(m) {
    var lbl = m;
    var parts = String(m).split('-');       // 2026-09-18 → 18/09/26
    if (parts.length === 3) lbl = parts[2] + '/' + parts[1] + '/' + parts[0].slice(2);
    h += '<button type="button" class="prov-pill' +
         (m === active ? ' active' : '') +
         '" data-maturity="' + esc(m) + '" onclick="optMat(this)">' + esc(lbl) + '</button>';
  });
  return h + '</div>';
}

window.optMat = function(btn) {
  var bar = btn.closest('.opt-mat-bar');
  if (!bar) return;
  var sub = bar.getAttribute('data-opt-sub');
  var maturity = btn.getAttribute('data-maturity');
  if (!sub || !maturity) return;
  Array.prototype.forEach.call(bar.querySelectorAll('.prov-pill'), function(b) {
    b.classList.toggle('active', b === btn);
  });
  loadOptSubtab(sub, maturity);
};

// ── Acionistas tab [WebUI v1.9] ────────────────────────────────────────
// 4 lazy subtabs (Visão Geral / Posição Acionária / Free Float /
// Estrutura Patrimonial) over the generic /sections/shareholders:<sub>
// endpoint — the v1.7 recipe: service + register() + shell partial + this
// loader. Payloads are the FLAT contract ({kpis, sections}); everything
// renders through the SAME generic renderer as Valuation/Proventos/Opções
// (valKpisHtml + valSectionsHtml + mountValCharts). No pills/maturity
// passthrough here — FRE data is annual, nothing is refetched client-side.
window.loadShSubtab = function(sub) {
  var panel = document.getElementById('tab-sh-' + sub);
  // [v2.0.2] _loading — the in-flight guard (the loadOptSubtab pattern).
  if (!panel || panel._loaded || panel._loading) return;
  var ticker = panel.getAttribute('data-ticker');
  if (!ticker) return;
  panel._loading = true;
  var gen = (panel._gen = (panel._gen || 0) + 1);   // [v2.0.8] this flight's token
  fetch('/api/webui/company/' + encodeURIComponent(ticker) +
        '/sections/shareholders:' + encodeURIComponent(sub) + '?_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(data) {
      panel._loading = false;
      // [v2.0.8] (a) a superseded request renders nothing — the
      // watchdog's Tentar novamente (or a newer load on the same
      // pane) bumps _gen and this flight's token went stale; (b) a
      // structured _error payload does NOT mark the pane loaded
      // (the old code set _loaded before rendering, so a failed
      // source kept the pane 'loaded' forever and the retry was
      // refused — the external review round's finding).
      if (gen !== (panel._gen || 0)) return;
      if (data && data._error) {
        panel.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>';
        return;
      }
      panel._loaded = true;
      renderShSubtab(panel, data);
    })
    .catch(function(err) {
      // [v2.0.9] The flight token guards the REJECTION path too
      // (the external review round's P1: the v2.0.8 guard covered
      // success only — a superseded flight's late error could wipe
      // the newer render and re-freeze the pane state).
      if (gen !== (panel._gen || 0)) return;
      panel._loading = false;
      panel.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
};

function renderShSubtab(panel, data) {
  if (data._error) {
    panel.innerHTML = '<div class="error">' + esc(data._error) + '</div>';
    return;
  }
  panel._valChartCfgs = {};
  var html = '';
  if (data.kpis && data.kpis.length) html += valKpisHtml(data.kpis);
  html += valSectionsHtml(data.sections || [], panel);
  panel.innerHTML = html || '<div class="loading">Sem dados</div>';
  mountValCharts(panel);
}

// ── Insiders tab [WebUI v1.10] ────────────────────────────────────────
// 4 lazy subtabs (Visão Geral / Movimentações / Por Cargo / Mensal) over
// the generic /sections/insiders:<sub> endpoint — the v1.7 recipe:
// service + register() + shell partial + this loader. Payloads are the
// FLAT contract ({kpis, sections}); everything renders through the SAME
// generic renderer as Valuation/Proventos/Opções/Acionistas (valKpisHtml
// + valSectionsHtml + mountValCharts). No pills/maturity passthrough —
// VLMO data is historical, nothing is refetched client-side.
window.loadInsSubtab = function(sub) {
  var panel = document.getElementById('tab-ins-' + sub);
  // [v2.0.2] _loading — the in-flight guard (the loadOptSubtab pattern).
  if (!panel || panel._loaded || panel._loading) return;
  var ticker = panel.getAttribute('data-ticker');
  if (!ticker) return;
  panel._loading = true;
  var gen = (panel._gen = (panel._gen || 0) + 1);   // [v2.0.8] this flight's token
  fetch('/api/webui/company/' + encodeURIComponent(ticker) +
        '/sections/insiders:' + encodeURIComponent(sub) + '?_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(data) {
      panel._loading = false;
      // [v2.0.8] (a) a superseded request renders nothing — the
      // watchdog's Tentar novamente (or a newer load on the same
      // pane) bumps _gen and this flight's token went stale; (b) a
      // structured _error payload does NOT mark the pane loaded
      // (the old code set _loaded before rendering, so a failed
      // source kept the pane 'loaded' forever and the retry was
      // refused — the external review round's finding).
      if (gen !== (panel._gen || 0)) return;
      if (data && data._error) {
        panel.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>';
        return;
      }
      panel._loaded = true;
      renderInsSubtab(panel, data);
    })
    .catch(function(err) {
      // [v2.0.9] The flight token guards the REJECTION path too
      // (the external review round's P1: the v2.0.8 guard covered
      // success only — a superseded flight's late error could wipe
      // the newer render and re-freeze the pane state).
      if (gen !== (panel._gen || 0)) return;
      panel._loading = false;
      panel.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
};

function renderInsSubtab(panel, data) {
  if (data._error) {
    panel.innerHTML = '<div class="error">' + esc(data._error) + '</div>';
    return;
  }
  panel._valChartCfgs = {};
  var html = '';
  if (data.kpis && data.kpis.length) html += valKpisHtml(data.kpis);
  html += valSectionsHtml(data.sections || [], panel);
  panel.innerHTML = html || '<div class="loading">Sem dados</div>';
  mountValCharts(panel);
}

// ── Macro page [WebUI v1.11] ─────────────────────────────────────────
// 8 lazy subtabs (Visão Geral / Juros / Inflação / Câmbio / Atividade /
// Retorno Real / Expectativas Focus / Curva de Juros) over the
// TICKER-LESS generic /macro/sections/macro:<sub> endpoint — same v1.7
// recipe as the company tabs minus the company: macro is market-wide,
// so the URL has no ticker segment and the panes carry no data-ticker.
// Payloads are the FLAT contract ({kpis, sections}); everything renders
// through the SAME generic renderer as every tab since v1.8
// (valKpisHtml + valSectionsHtml + mountValCharts). No pills/passthrough
// — the range bar on history charts filters client-side (valChartRange).
window.loadMacroSubtab = function(sub) {
  var panel = document.getElementById('tab-macro-' + sub);
  // [v2.0.2] _loading — the in-flight guard (the loadOptSubtab pattern).
  if (!panel || panel._loaded || panel._loading) return;
  panel._loading = true;
  var gen = (panel._gen = (panel._gen || 0) + 1);   // [v2.0.8] this flight's token
  fetch('/api/webui/macro/sections/macro:' + encodeURIComponent(sub) +
        '?_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(data) {
      panel._loading = false;
      // [v2.0.8] (a) a superseded request renders nothing — the
      // watchdog's Tentar novamente (or a newer load on the same
      // pane) bumps _gen and this flight's token went stale; (b) a
      // structured _error payload does NOT mark the pane loaded
      // (the old code set _loaded before rendering, so a failed
      // source kept the pane 'loaded' forever and the retry was
      // refused — the external review round's finding).
      if (gen !== (panel._gen || 0)) return;
      if (data && data._error) {
        panel.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>';
        return;
      }
      panel._loaded = true;
      renderMacroSubtab(panel, data);
    })
    .catch(function(err) {
      // [v2.0.9] The flight token guards the REJECTION path too
      // (the external review round's P1: the v2.0.8 guard covered
      // success only — a superseded flight's late error could wipe
      // the newer render and re-freeze the pane state).
      if (gen !== (panel._gen || 0)) return;
      panel._loading = false;
      panel.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
};

function renderMacroSubtab(panel, data) {
  if (data._error) {
    panel.innerHTML = '<div class="error">' + esc(data._error) + '</div>';
    return;
  }
  panel._valChartCfgs = {};
  var html = '';
  // [v2.0.10] The 🛰️ freshness line rides the MACRO subtabs too (the
  // review round's minimax 3: the line existed only on the overviews —
  // click "Selic"/"IPCA" and the same source's staleness warning
  // vanished; the per-slug payloads carry it since this round).
  if (data.freshness) {
    html += '<div class="fin-cache-note fin-freshness">' + esc(data.freshness) + '</div>';
  }
  if (data.kpis && data.kpis.length) html += valKpisHtml(data.kpis);
  html += valSectionsHtml(data.sections || [], panel);
  panel.innerHTML = html || '<div class="loading">Sem dados</div>';
  mountValCharts(panel);
}

// ── Mercado page [WebUI v1.12 / v1.13] ───────────────────────────────
// Family subtab loaders over the TICKER-LESS generic /mercado/sections/
// <family>:<sub> endpoint — same v1.11 macro recipe (market-wide payload,
// no ticker segment, FLAT contract, generic renderer). The page carries
// one more level than macro: FAMILY pills (focus v1.12, fluxo v1.13,
// índices v1.14, inflação v1.15, juros v1.16, ações v1.17, proventos
// v1.18). The per-family loaders only differ by the family key, so
// ONE factory builds them (pane id tab-<family>-<sub>, endpoint key
// <family>:<sub>) — the v1.13 fluxo family was a one-line addition.
function mercadoLoader(family) {
  return function(sub) {
    var panel = document.getElementById('tab-' + family + '-' + sub);
    // [v2.0.2] _loading — the in-flight guard (the loadOptSubtab pattern).
    if (!panel || panel._loaded || panel._loading) return;
    panel._loading = true;
    var gen = (panel._gen = (panel._gen || 0) + 1);   // [v2.0.8] this flight's token
    fetch('/api/webui/mercado/sections/' + family + ':' +
          encodeURIComponent(sub) + '?_t=' + Date.now())
      .then(function(r) { return r.json(); })
      .then(function(data) {
        panel._loading = false;
        // [v2.0.8] (a) a superseded request renders nothing — the
        // watchdog's Tentar novamente (or a newer load on the same
        // pane) bumps _gen and this flight's token went stale; (b) a
        // structured _error payload does NOT mark the pane loaded
        // (the old code set _loaded before rendering, so a failed
        // source kept the pane 'loaded' forever and the retry was
        // refused — the external review round's finding).
        if (gen !== (panel._gen || 0)) return;
        if (data && data._error) {
          panel.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>';
          return;
        }
        panel._loaded = true;
        renderMercadoSubtab(panel, data);
      })
      .catch(function(err) {
        // [v2.0.9] The flight token guards the REJECTION path too
        // (the external review round's P1: the v2.0.8 guard covered
        // success only — a superseded flight's late error could wipe
        // the newer render and re-freeze the pane state).
        if (gen !== (panel._gen || 0)) return;
        panel._loading = false;
        panel.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
      });
  };
}

function renderMercadoSubtab(panel, data) {
  if (data._error) {
    panel.innerHTML = '<div class="error">' + esc(data._error) + '</div>';
    return;
  }
  panel._valChartCfgs = {};
  var html = '';
  // [v2.0.9] The 🛰️ freshness line (the roadmap's "inline data
  // freshness + gap indicators"): source · last observation · last
  // sync · missing-month warning — above the KPIs it describes.
  if (data.freshness) {
    html += '<div class="fin-cache-note fin-freshness">' + esc(data.freshness) + '</div>';
  }
  if (data.kpis && data.kpis.length) html += valKpisHtml(data.kpis);
  html += valSectionsHtml(data.sections || [], panel);
  panel.innerHTML = html || '<div class="loading">Sem dados</div>';
  mountValCharts(panel);
}

window.loadFocusSubtab = mercadoLoader('focus');   // [v1.12] Boletim Focus
window.loadFluxoSubtab = mercadoLoader('fluxo');   // [v1.13] B3 flow
window.loadIndicesSubtab = mercadoLoader('indices'); // [v1.14] B3 índices
window.loadInflacaoSubtab = mercadoLoader('inflacao'); // [v1.15] índices de preços
window.loadJurosSubtab = mercadoLoader('juros'); // [v1.16] taxas de juros
window.loadPoupancaSubtab = mercadoLoader('poupanca'); // [v1.23] caderneta (× IPCA × CDI)
window.loadAcoesSubtab = mercadoLoader('acoes'); // [v1.17] ações B3 + evolução
window.loadDividendosSubtab = mercadoLoader('dividendos'); // [v1.18] proventos (BDR split)

// ── Ferramentas — Comparação [WebUI v1.27] ─────────────────────────────
// The first tool of the new Ferramentas main tab: 2-4 companies side by
// side, the online-shop way. Three layers, all owned by this block:
//
//   1. THE PICKER — debounced bridge-DB search (arrow-key navigable
//      dropdown, Enter adds the highlighted row or the typed ticker),
//      one chip per selected company (color dot + ✕), the selection in
//      the URL (?t=PETR4.VALE3 — shareable, survives reload). The
//      input disables itself at 4 companies (the max — no error toast
//      needed, the placeholder explains).
//   2. THE GRID — one COLUMN per company, metric rows grouped by theme,
//      the label column sticky on mobile horizontal scroll. The BEST
//      value of each row is ranked SERVER-side (green cell + ✓; cheaper
//      multiples, higher profitability, lower debt — size metrics don't
//      rank); the column header is a company card (dot, ticker link,
//      name, sector, last price + day change).
//   3. THE CHARTS — leader KPI cards (Menor P/L, Menor EV/EBITDA, Maior
//      ROE, Maior Div Yield) + the normalized Perfil Comparado radar +
//      grouped bars (múltiplos/margens/crescimento/dividendos, server
//      configs drawn through the shared renderValChart) + the base-100
//      performance line with range pills (1A/3A/5A/Tudo — re-sliced and
//      re-normalized client-side from the raw month-end closes payload).
//
// Payload: GET /api/webui/tools/comparison?tickers=… (webui/services/
// comparison.py — payload-cached on the composite fingerprint of every
// compared ticker, the v1.26.1 webui_payloads foundation; first builds
// compute every company's ratios/annual/growth/dividends and can take a
// few seconds — the loading line says so).

// [v1.28.1] The tools' shared LOADING CARD — the one-line italic
// "Carregando…" was easy to miss on the slow first builds (the
// screener's first pass on a 40-company sector runs MINUTES — the
// user saw a blank page and asked for a "carregando" message). A
// spinner + what's loading + why it can be slow + a live elapsed
// counter, one card per tool, timers tracked by id.
var _toolLoadTimers = {};

// [v1.28.2] + the optional Cancelar button (cancelFn = a global handler
// name for the inline onclick): the screener's minutes-long first pass is
// cancellable; the other tools pass nothing and render exactly as before.
function toolLoadingHtml(id, title, hint, cancelFn) {
  return '<div class="cmp-loading" id="' + id + '" role="status" aria-live="polite">' +
    '<div class="cmp-loading-spin" aria-hidden="true"></div>' +
    '<div class="cmp-loading-body">' +
    '<div class="cmp-loading-title">' + title + '</div>' +
    (hint ? '<div class="cmp-loading-hint">' + hint + '</div>' : '') +
    '<div class="cmp-loading-elapsed" id="' + id + '-elapsed">carregando…</div>' +
    '</div>' +
    (cancelFn
      ? '<button type="button" class="cmp-range-btn cmp-loading-cancel" onclick="' +
        cancelFn + '">Cancelar</button>'
      : '') +
    '</div>';
}

function toolLoadingStart(id) {
  toolLoadingStop(id);
  var t0 = Date.now();
  var el = function() {
    var node = document.getElementById(id + '-elapsed');
    if (!node) { delete _toolLoadTimers[id]; return; }
    var s = Math.floor((Date.now() - t0) / 1000);
    node.textContent = 'carregando há ' + (s < 60 ? s + 's'
      : Math.floor(s / 60) + 'min ' + (s % 60) + 's');
  };
  el();
  _toolLoadTimers[id] = setInterval(el, 1000);
}

function toolLoadingStop(id) {
  if (_toolLoadTimers[id]) { clearInterval(_toolLoadTimers[id]); delete _toolLoadTimers[id]; }
}

// [v1.28.4] CROSS-TOOL NAVIGATION — the glue over the ?s=/?b=/?t=
// deep links that already existed ("abrir no Screener" / "simular no
// Backtest" / "comparar"). One global per destination: validate the
// B3 shape, switch the family pill (the click drives Alpine's family
// state — the same lever the deep-link boots pull), then hand the
// ticker to the tool's own setter (which owns its ?key= URL sync and
// its load). A same-ticker no-op is fine: the pill click alone
// reveals the already-rendered screen.
function _toolTk(tk) {
  tk = String(tk || '').trim().toUpperCase();
  return /^[A-Z0-9]{4,6}$/.test(tk) ? tk : '';
}

window.toolOpenScreener = function(tk) {
  tk = _toolTk(tk);
  if (!tk) return;
  var pill = document.getElementById('family-pill-screener');
  if (pill) { try { pill.click(); } catch (e) { /* noop */ } }
  scrSetTicker(tk);
  scrFocusPicker();
};

window.toolOpenBacktest = function(tk) {
  tk = _toolTk(tk);
  if (!tk) return;
  var pill = document.getElementById('family-pill-backtest');
  if (pill) { try { pill.click(); } catch (e) { /* noop */ } }
  btToolSetTicker(tk);
  btToolFocusPicker();
};

window.toolCompare = function(tk) {
  tk = _toolTk(tk);
  if (!tk) return;
  var pill = document.getElementById('family-pill-comparacao');
  if (pill) { try { pill.click(); } catch (e) { /* noop */ } }
  // adding the ticker joins (or heads) the current selection — the
  // chips stay editable; cmpMaybeLoad re-renders only when 2+ exist.
  cmpAddTicker(tk);
  cmpFocusPicker();
};

var CMP_MAX = 4;
var CMP_COLORS = ['#0d9488', '#f59e0b', '#8b5cf6', '#e11d48'];
var cmpState = { tickers: [], perfRange: '1A', histRange: '1A', data: null, activeIdx: -1 };

window.cmpFocusPicker = function() {
  var el = document.getElementById('cmp-search');
  if (el) el.focus();
};

function initToolsPage() {
  var root = document.getElementById('tools-root');
  // [WebUI 2.0] element-scoped guard (was cmpState.booted): the
  // no-reload tab navigation swaps #content wholesale — a module-level
  // guard would leave a REVISITED tools page dead (fresh DOM, no
  // wiring). The module state (tickers, ranges, data) deliberately
  // SURVIVES the navigation: coming back to Ferramentas restores the
  // comparison/screener/backtest in progress — the SD.Next tab-state
  // behavior (their tabs keep every tab's state alive client-side).
  if (!root || root._booted) return;
  root._booted = true;

  // Deep link: ?t=PETR4.VALE3 (dots — tickers never carry them).
  try {
    var q = new URLSearchParams(window.location.search).get('t') || '';
    q.toUpperCase().split('.').forEach(function(tk) {
      if (/^[A-Z0-9]{4,6}$/.test(tk) && cmpState.tickers.length < CMP_MAX &&
          cmpState.tickers.indexOf(tk) < 0) cmpState.tickers.push(tk);
    });
  } catch (e) { /* noop */ }

  var input = document.getElementById('cmp-search');
  var drop = document.getElementById('cmp-dropdown');

  // [v1.28] Screener — the second tool boots alongside (its own pane;
  // its own guards, independent of the comparison picker's elements).
  // [v1.28.1] Backtest — the third tool (moved from the company tab;
  // its own picker + ?b= deep link, same boot pattern).
  initScreener();
  initBacktestTool();
  // [v2.1.7] Correlação — the fourth tool (the ativos × macro matrix).
  initCorrelacaoTool();

  if (!input || !drop) return;

  var debounce = null;
  input.addEventListener('input', function() {
    clearTimeout(debounce);
    // [v2.0.13] abort the in-flight search on EVERY input change (the
    // same openai 2.1 fix — see the backtest picker's comment).
    if (drop._searchAbort) { try { drop._searchAbort.abort(); } catch (e) {} }
    var q = input.value.trim();
    if (!q) { cmpDropHide(drop); return; }
    debounce = setTimeout(function() { cmpDropSearch(drop, q); }, 250);
  });
  input.addEventListener('keydown', function(ev) {
    var items = drop._items || [];
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
      if (!items.length) return;
      ev.preventDefault();
      cmpState.activeIdx = ev.key === 'ArrowDown'
        ? Math.min(cmpState.activeIdx + 1, items.length - 1)
        : Math.max(cmpState.activeIdx - 1, 0);
      cmpDropRender(drop);
    } else if (ev.key === 'Enter') {
      ev.preventDefault();
      var tk = (cmpState.activeIdx >= 0 && items[cmpState.activeIdx])
        ? items[cmpState.activeIdx].ticker
        : input.value.trim().toUpperCase();
      if (tk) { cmpAddTicker(tk); input.value = ''; cmpDropHide(drop); }
    } else if (ev.key === 'Escape') {
      cmpDropHide(drop);
    }
  });
  // Click outside closes the dropdown — ONE listener per process
  // ([WebUI 2.0] each revisit used to stack another on document; the
  // fresh query keeps it working on the CURRENT dropdown after the
  // no-reload navigation swapped the page).
  if (!window._cmpDocClickWired) {
    window._cmpDocClickWired = true;
    document.addEventListener('click', function(ev) {
      var d = document.getElementById('cmp-dropdown');
      if (d && !d.hidden && d.parentNode && !d.parentNode.contains(ev.target)) {
        cmpDropHide(d);
      }
    });
  }

  cmpRenderChips();
  if (cmpState.tickers.length >= 2) cmpLoad(); else cmpShowEmpty();
}

// ═══ [v2.1.7] FERRAMENTAS → CORRELAÇÃO — ativos × macro ════════════════════
// The ativos × macro correlation matrix (openai's v2.1.1 pick — the
// user's call: "this one, i actually belive should go to 🧰
// Ferramentas"): 2-4 tickers × the macro series the SGS sync carries,
// Pearson over monthly returns, windows 1A/2A/3A/5A — pills re-fetch
// server-side, the picker rides the comparison's own search endpoint.
var corrState = { tickers: [], window: 2, gen: 0, data: null };

window.corrFocusPicker = function() {
  var el = document.getElementById('corr-search');
  if (el) { try { el.focus(); } catch (e) {} }
};

function initCorrelacaoTool() {
  // the ?c= deep link (dots, the ?t= convention).
  try {
    var q = new URLSearchParams(window.location.search).get('c') || '';
    q.toUpperCase().split('.').forEach(function(tk) {
      if (/^[A-Z0-9]{4,6}$/.test(tk) && corrState.tickers.length < 4 &&
          corrState.tickers.indexOf(tk) < 0) corrState.tickers.push(tk);
    });
  } catch (e) { /* noop */ }
  var input = document.getElementById('corr-search');
  var drop = document.getElementById('corr-dropdown');
  if (!input || !drop) return;
  var debounce = null;
  input.addEventListener('input', function() {
    clearTimeout(debounce);
    if (drop._abort) { try { drop._abort.abort(); } catch (e) {} }
    var q = input.value.trim();
    if (!q) { drop.hidden = true; drop._items = null; return; }
    debounce = setTimeout(function() {
      drop._abort = (typeof AbortController !== 'undefined')
        ? new AbortController() : null;
      fetch('/api/webui/tools/comparison/search?q=' + encodeURIComponent(q),
            drop._abort ? { signal: drop._abort.signal } : {})
        .then(function(r) { return r.json(); })
        .then(function(d) { corrDropRender(drop, (d && d.results) || []); })
        .catch(function(err) {
          if (err && err.name === 'AbortError') return;
          drop.hidden = true; drop._items = null;
        });
    }, 250);
  });
  input.addEventListener('keydown', function(ev) {
    if (ev.key !== 'Enter') return;
    ev.preventDefault();
    var items = drop._items || [];
    if (items.length) corrAddTicker(items[0].ticker);
    else corrAddTicker(input.value.trim().toUpperCase());
    input.value = ''; drop.hidden = true; drop._items = null;
  });
  document.addEventListener('click', function(ev) {
    if (drop && !drop.hidden && drop.parentNode &&
        !drop.parentNode.contains(ev.target)) {
      drop.hidden = true; drop._items = null;
    }
  });
  corrRenderChips();
  // [v2.1.8] ONE ticker is enough (the user's ask: "whi its needed to
  // have 2 tickers to be coorelated with macro? we can start with just
  // 1, up to 4") — the macro columns are the point.
  if (corrState.tickers.length >= 1) corrLoad(); else corrShowEmpty();
}

function corrDropRender(drop, items) {
  drop._items = items;
  var html = '';
  items.forEach(function(it) {
    var already = corrState.tickers.indexOf(it.ticker) >= 0;
    html += '<button type="button" class="cmp-drop-item' +
      (already ? ' added' : '') + '" data-tk="' + esc(it.ticker) + '">' +
      '<span class="cmp-drop-tk">' + esc(it.ticker) + '</span>' +
      '<span class="cmp-drop-name">' + esc(it.name || '') + '</span>' +
      (already ? '<span class="cmp-drop-added">na correlação</span>' : '') +
      '</button>';
  });
  drop.innerHTML = html;
  drop.hidden = false;
  Array.prototype.forEach.call(drop.querySelectorAll('.cmp-drop-item'), function(btn) {
    btn.addEventListener('click', function() {
      corrAddTicker(btn.getAttribute('data-tk') || '');
      var input = document.getElementById('corr-search');
      if (input) input.value = '';
      drop.hidden = true; drop._items = null;
    });
  });
}

function corrAddTicker(tk) {
  tk = String(tk || '').trim().toUpperCase();
  if (!/^[A-Z0-9]{4,6}$/.test(tk) || corrState.tickers.indexOf(tk) >= 0 ||
      corrState.tickers.length >= 4) return;
  corrState.tickers.push(tk);
  corrRenderChips();
  corrLoad();
}

window.corrRemoveTicker = function(tk) {
  var i = corrState.tickers.indexOf(tk);
  if (i >= 0) corrState.tickers.splice(i, 1);
  corrRenderChips();
  // [v2.1.8] one is enough — and the empty-state transition bumps the
  // generation token too (openai's v2.1.8 review: an in-flight previous
  // response could render the old matrix over the empty state).
  if (corrState.tickers.length >= 1) corrLoad(); else corrShowEmpty();
};

function corrRenderChips() {
  var box = document.getElementById('corr-chips');
  if (!box) return;
  box.innerHTML = corrState.tickers.map(function(tk) {
    return '<span class="cmp-chip"><span class="cmp-chip-dot"></span>' +
      esc(tk) +
      '<button type="button" class="cmp-chip-x" aria-label="Remover ' + esc(tk) +
      '" onclick="corrRemoveTicker(\'' + esc(tk) + '\')">✕</button></span>';
  }).join('');
}

function corrShowEmpty() {
  var box = document.getElementById('corr-result');
  if (!box) return;
  // [v2.1.8] the switch-to-empty invalidates any in-flight response
  // (a late-landing matrix would render over the empty state).
  corrState.gen = (corrState.gen || 0) + 1;
  box.innerHTML = '';
  var empty = document.getElementById('corr-empty');
  if (empty) box.appendChild(empty);
}

function corrSetWindow(w) {
  if (w === corrState.window) return;
  corrState.window = w;
  corrLoad();
}

function corrLoad() {
  var box = document.getElementById('corr-result');
  if (!box) return;
  if (corrState.tickers.length < 1) { corrShowEmpty(); return; }
  var gen = ++corrState.gen;
  box.innerHTML = '<span class="loading">⏳ Calculando correlações…</span>';
  fetch('/api/webui/tools/correlacao?tickers=' +
        encodeURIComponent(corrState.tickers.join(',')) +
        '&window=' + corrState.window)
    .then(function(r) { return r.json(); })
    .then(function(j) {
      if (gen !== corrState.gen) return;
      corrRender(j);
    })
    .catch(function(err) {
      if (gen !== corrState.gen) return;
      box.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
}

function corrCellBg(r) {
  // teal = positive, red = negative, alpha = |r| (the heatmap read).
  if (r === null || r === undefined) return '';
  var a = Math.min(0.85, Math.abs(r) * 0.85 + 0.06).toFixed(2);
  return r >= 0 ? 'rgba(13,148,136,' + a + ')' : 'rgba(220,38,38,' + a + ')';
}

function corrRender(j) {
  var box = document.getElementById('corr-result');
  if (!box) return;
  if (j._error || j.status === 'error') {
    box.innerHTML = '<div class="error">' +
      esc(j._error || j.error || 'Erro.') + '</div>';
    return;
  }
  corrState.data = j;
  var keys = j.keys || [];
  var labels = j.labels || {};
  var hints = j.hints || {};
  var isMacro = j.is_macro || {};
  var months = j.months || {};
  var html = '<div class="cart-sec-head"><h3>🔗 Matriz de correlação — retornos mensais</h3>' +
    '<div class="prov-pills">' +
    [1, 2, 3, 5].map(function(w) {
      return '<button type="button" class="prov-pill' +
        (j.window === w ? ' active' : '') + '" onclick="corrSetWindow(' + w + ')"' +
        ' title="Janela de ' + w + ' ano(s) — retornos mensais">' +
        (w === 5 ? '5A' : w + 'A') + '</button>';
    }).join('') + '</div></div>';
  html += '<div class="cart-table-wrap"><table class="val-table corr-matrix"><thead><tr><th>' +
    (j.window_label || '') + '</th>';
  keys.forEach(function(ck) {
    html += '<th class="th-num" title="' + valEsc(hints[ck] || ck) + '">' +
      valEsc(labels[ck] || ck) + '</th>';
  });
  html += '</tr></thead><tbody>';
  keys.forEach(function(rk, ri) {
    html += '<tr><td class="cart-name" title="' +
      valEsc(hints[rk] || rk) + ' · ' + (months[rk] || 0) + ' meses">' +
      valEsc(labels[rk] || rk) +
      (isMacro[rk] ? ' <span class="muted" style="font-size:10px;">macro</span>' : '') +
      '</td>';
    (j.matrix[ri] || []).forEach(function(cell) {
      var r = cell.r;
      // [v2.1.8] claude 5 — the significance cue: a cell whose |r| is
      // under 2/√n (the ~95% bar the server computed) renders MUTED —
      // the color stays, the number says "this could be noise".
      var muted = (r !== null && r !== undefined && cell.sig === false);
      html += '<td class="val-val corr-cell' + (muted ? ' corr-cell-muted' : '') + '" style="' +
        (r !== null && r !== undefined
           ? 'background:' + corrCellBg(r) + ';color:' +
             (Math.abs(r) > 0.55 ? '#fff' : 'inherit') + ';'
           : '') + '" title="r = ' + valEsc(cell.text) + ' · ' +
        (cell.n || 0) + ' meses em comum' +
        (muted ? ' · abaixo do ruído (|r| < 2/√n)' : '') + '">' +
        valEsc(cell.text) + '</td>';
    });
    html += '</tr>';
  });
  html += '</tbody></table></div>';
  if ((j.notes || []).length) {
    html += '<ul class="cart-notes-list">' +
      j.notes.map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
      '</ul>';
  }
  box.innerHTML = html;
}
window.corrSetWindow = corrSetWindow;


function cmpDropSearch(drop, q) {
  // [v2.0.12] qwen's roadmap item — the 250ms debounce was already
  // here; the ABORT now rides too: a slow earlier search can no
  // longer land AFTER a newer one and render stale results over the
  // fresh dropdown (the controller lives on the drop node, so a
  // re-rendered pane gets a fresh one automatically).
  if (drop._searchAbort) { try { drop._searchAbort.abort(); } catch (e) {} }
  drop._searchAbort = (typeof AbortController !== 'undefined')
    ? new AbortController() : null;
  fetch('/api/webui/tools/comparison/search?q=' + encodeURIComponent(q),
        drop._searchAbort ? { signal: drop._searchAbort.signal } : {})
    .then(function(r) { return r.json(); })
    .then(function(d) {
      var items = (d && d.results) || [];
      if (!items.length) {
        drop._items = null; cmpState.activeIdx = -1;
        drop.hidden = true;
        return;
      }
      drop._items = items;
      cmpState.activeIdx = -1;
      cmpDropRender(drop);
    })
    .catch(function(err) {
      if (err && err.name === 'AbortError') return;  // superseded — the newer flight owns the drop
      cmpDropHide(drop);
    });
}

function cmpDropRender(drop) {
  var items = drop._items || [];
  var html = '';
  items.forEach(function(it, i) {
    var already = cmpState.tickers.indexOf(it.ticker) >= 0;
    html += '<button type="button" class="cmp-drop-item' +
      (i === cmpState.activeIdx ? ' active' : '') + (already ? ' added' : '') +
      '" data-tk="' + esc(it.ticker) + '">' +
      '<span class="cmp-drop-tk">' + esc(it.ticker) + '</span>' +
      '<span class="cmp-drop-name">' + esc(it.name || '') + '</span>' +
      (already ? '<span class="cmp-drop-added">na comparação</span>' : '') +
      '</button>';
  });
  drop.innerHTML = html;
  drop.hidden = false;
  Array.prototype.forEach.call(drop.querySelectorAll('.cmp-drop-item'), function(btn) {
    btn.addEventListener('click', function() {
      var input = document.getElementById('cmp-search');
      cmpAddTicker(btn.getAttribute('data-tk') || '');
      if (input) input.value = '';
      cmpDropHide(drop);
    });
  });
}

function cmpDropHide(drop) {
  drop.hidden = true;
  drop._items = null;
  cmpState.activeIdx = -1;
}

function cmpAddTicker(tk) {
  tk = String(tk || '').trim().toUpperCase();
  // Same B3 shape the server validates — a ticker from ANY source (search
  // results included) must match before it reaches an onclick attribute.
  if (!/^[A-Z0-9]{4,6}$/.test(tk) || cmpState.tickers.indexOf(tk) >= 0 ||
      cmpState.tickers.length >= CMP_MAX) return;
  cmpState.tickers.push(tk);
  cmpRenderChips();
  cmpMaybeLoad();
}

window.cmpRemoveTicker = function(tk) {
  var i = cmpState.tickers.indexOf(tk);
  if (i >= 0) cmpState.tickers.splice(i, 1);
  cmpRenderChips();
  cmpMaybeLoad();
};

function cmpRenderChips() {
  var box = document.getElementById('cmp-chips');
  var input = document.getElementById('cmp-search');
  if (!box) return;
  var full = cmpState.tickers.length >= CMP_MAX;
  if (input) {
    input.disabled = full;
    input.placeholder = full
      ? 'Máximo de ' + CMP_MAX + ' empresas — remova uma para trocar'
      : 'Buscar empresa ou ticker (ex.: PETR4, Petrobras…)';
  }
  if (!cmpState.tickers.length) { box.innerHTML = ''; box.hidden = true; return; }
  box.hidden = false;
  var html = '';
  cmpState.tickers.forEach(function(tk, i) {
    html += '<span class="cmp-chip" style="--chip-color:' + safeColor(CMP_COLORS[i % CMP_COLORS.length], '#0d9488') + '">' +
      '<span class="cmp-chip-dot"></span>' + esc(tk) +
      '<button type="button" class="cmp-chip-x" title="Remover ' + esc(tk) +
      '" onclick="cmpRemoveTicker(\'' + esc(tk) + '\')">✕</button></span>';
  });
  var hint = cmpState.tickers.length >= 2 ? '' :
    '<span class="cmp-chip-hint">escolha mais ' + (2 - cmpState.tickers.length) +
    ' empresa' + (2 - cmpState.tickers.length > 1 ? 's' : '') + ' para comparar</span>';
  box.innerHTML = html + hint;
}

function cmpMaybeLoad() {
  cmpSyncUrl();
  if (cmpState.tickers.length >= 2) cmpLoad();
  else cmpShowEmpty();
}

function cmpSyncUrl() {
  // [v1.28] URLSearchParams — only THIS tool's ?t= key is rewritten;
  // the screener's ?s= deep link (and anything else) survives.
  try {
    var url = new URL(window.location.href);
    if (cmpState.tickers.length) {
      url.searchParams.set('t', cmpState.tickers.join('.'));
    } else {
      url.searchParams.delete('t');
    }
    // [v2.0.7] keep the current entry's history STATE (the tools used to
    // wipe it to '' — the deep-nav popstate marker died on every picker
    // change and back/forward fell to the dead path).
    window.history.replaceState(history.state, '', url.pathname + url.search);
  } catch (e) { /* noop */ }
}

function cmpShowEmpty() {
  var box = document.getElementById('cmp-result');
  if (!box) return;
  destroyChartsIn(box);
  cmpState.data = null;
  box.innerHTML =
    '<div class="cmp-empty">' +
    '<div class="cmp-empty-icon">⚖️</div>' +
    '<p class="cmp-empty-title">Escolha de 2 a 4 empresas para comparar</p>' +
    '<p class="cmp-empty-hint">Busque por ticker ou nome acima. A comparação ' +
    'abre com a cotação histórica de cada empresa lado a lado, depois mostra ' +
    'os indicadores por tema com o melhor valor de cada linha destacado, ' +
    'e fecha com o radar de perfil, os múltiplos, as margens, o ' +
    'crescimento e o desempenho da ação em base 100.</p></div>';
}

// [v1.28.2] STALE-RESPONSE GUARD — removing/adding a ticker re-enters
// cmpLoad while a slow first build is still in flight; the older answer
// used to be free to land LAST and overwrite the newer comparison (and
// to kill ITS elapsed timer — both loads share the 'cmp-load' id).
// Every load takes a ticket from this counter; a response only touches
// the pane while it still holds the LATEST ticket.
// [v1.28.4] + CANCELAR (the screener's pattern extended here — "the
// screener's Cancelar pattern extended to Comparação/Backtest"): the
// loading card carries the button, the fetch rides an AbortController,
// and the pane rests on a cancel message while the server keeps
// computing and caching (the retry rides ⚡).
var cmpReqSeq = 0;
var cmpAbort = null;

function cmpLoad() {
  var box = document.getElementById('cmp-result');
  if (!box) return;
  var seq = ++cmpReqSeq;
  if (cmpAbort) { try { cmpAbort.abort(); } catch (e) { /* noop */ } }
  var ac = (typeof AbortController !== 'undefined') ? new AbortController() : null;
  cmpAbort = ac;
  cmpMedStop();  // a new comparison owns the medians pane too
  destroyChartsIn(box);
  cmpState.data = null;
  // [v1.28.1] the shared loading card — spinner + ticker set + elapsed
  // (the ask: "while its loading it should display some message to say
  // its carregando"). [v1.28.4] the card now carries a Cancelar button.
  box.innerHTML = toolLoadingHtml('cmp-load',
    'Comparando ' + esc(cmpState.tickers.join(' × ')),
    'Os indicadores de cada empresa são calculados na primeira vez — ' +
    'pode levar alguns segundos.', 'cmpCancel()');
  toolLoadingStart('cmp-load');
  fetch('/api/webui/tools/comparison?tickers=' +
        encodeURIComponent(cmpState.tickers.join(',')) +
        '&_t=' + Date.now(), ac ? { signal: ac.signal } : undefined)
    .then(function(r) { return r.json(); })
    .then(function(data) {
      if (seq !== cmpReqSeq) return;  // superseded — a newer set owns the pane
      if (cmpAbort === ac) cmpAbort = null;
      toolLoadingStop('cmp-load');
      if (!data || data.status !== 'ok') {
        box.innerHTML = '<div class="error">' +
          esc((data && data.error) || 'falha na comparação') + '</div>';
        return;
      }
      cmpState.data = data;
      cmpRender(box, data);
    })
    .catch(function(err) {
      if (seq !== cmpReqSeq) return;  // superseded — stay quiet
      if (cmpAbort === ac) cmpAbort = null;
      toolLoadingStop('cmp-load');
      if (ac && err && err.name === 'AbortError') return;  // Cancelar owns the UI
      box.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
}

// [v1.28.4] Cancelar — kills the WAIT, not the work (the scrCancel
// rule): the chips stay so the selection is one click from a retry.
window.cmpCancel = function() {
  cmpReqSeq++;
  if (cmpAbort) { try { cmpAbort.abort(); } catch (e) { /* noop */ } cmpAbort = null; }
  cmpMedStop();
  toolLoadingStop('cmp-load');
  var box = document.getElementById('cmp-result');
  if (!box) return;
  destroyChartsIn(box);
  box.innerHTML =
    '<div class="cmp-empty">' +
    '<p class="cmp-empty-title">Comparação cancelada.</p>' +
    '<p class="cmp-empty-hint">O servidor continua calculando os ' +
    'indicadores em segundo plano — quando terminar, a comparação de ' +
    esc(cmpState.tickers.join(' × ')) + ' sai pré-calculada (⚡).</p>' +
    '<p class="scr-back"><button type="button" class="cmp-range-btn" ' +
    'onclick="cmpRetry()">comparar ' + esc(cmpState.tickers.join(' × ')) +
    ' novamente</button></p></div>';
};

window.cmpRetry = function() { cmpLoad(); };

function cmpRender(box, data) {
  // The Cotação Histórica cards open the comparison (the product-photo
  // slot of the online-shop layout), then the grid, then the charts.
  var html = cmpHistHtml(data);
  html += cmpGridHtml(data);
  html += cmpChartsHtml(data);
  if (data.cache_note) {
    html += '<p class="fin-cache-note"><span class="fin-cache-bolt">⚡</span> ' +
      esc(data.cache_note) + '</p>';
  }
  if (data.errors && data.errors.length) {
    html += '<p class="cmp-errors">⚠️ ' + esc(data.errors.join(' · ')) + '</p>';
  }
  box.innerHTML = html;
  cmpMountCharts(box, data);
  // [v1.28.4] the Mediana do Setor column fills progressively — the
  // grid is already on screen; the medians land in their cells when
  // the (possibly slow, first-time) sector build answers.
  cmpLoadMedians();
}

// ── the grid (online-shop comparison table) ──

function cmpCoCardHtml(c) {
  var varHtml = (c.var_day === null || c.var_day === undefined)
    ? '' : ' <span class="cmp-co-var">' + fmtPctColored(c.var_day) + '</span>';
  // [v1.28.4] CROSS-TOOL LINKS — every column card carries the two
  // jumps (🎯 abrir no Screener, ⏪ simular no Backtest) beside the ✕:
  // the analysis flow continues from whoever won the line.
  return '<div class="cmp-co-card">' +
    '<div class="cmp-co-top">' +
    '<span class="cmp-dot" style="background:' + safeColor(c.color, '#0d9488') + '"></span>' +
    '<a class="cmp-co-tk" href="/webui/company/' + encodeURIComponent(c.ticker) + '">' +
    esc(c.ticker) + '</a>' +
    '<span class="cmp-tool-links">' +
    '<button type="button" class="cmp-tool-link" title="Abrir ' + esc(c.ticker) +
    ' no Screener" onclick="toolOpenScreener(\'' + esc(c.ticker) + '\')">🎯</button>' +
    '<button type="button" class="cmp-tool-link" title="Simular ' + esc(c.ticker) +
    ' no Backtest" onclick="toolOpenBacktest(\'' + esc(c.ticker) + '\')">⏪</button>' +
    '</span>' +
    '<button type="button" class="cmp-co-x" title="Remover ' + esc(c.ticker) +
    ' da comparação" onclick="cmpRemoveTicker(\'' + esc(c.ticker) + '\')">✕</button>' +
    '</div>' +
    (c.name ? '<div class="cmp-co-name" title="' + esc(c.name) + '">' + esc(c.name) + '</div>' : '') +
    (c.sector ? '<div class="cmp-co-sector" title="' + esc(c.sector) + '">' + esc(c.sector) + '</div>' : '') +
    '<div class="cmp-co-price">' + fmtBRL(c.price) + varHtml + '</div>' +
    (c.error ? '<div class="cmp-co-err" title="Algumas fontes de dados desta empresa falharam — os indicadores dela vêm parciais">' + esc(c.error) + '</div>' : '') +
    '</div>';
}

function cmpGridHtml(data) {
  var n = data.companies.length;
  var html = '<div class="cmp-gridwrap"><table class="cmp-grid"><thead><tr>' +
    '<th class="cmp-corner" scope="col">Indicador</th>';
  data.companies.forEach(function(c) {
    html += '<th class="cmp-co" scope="col">' + cmpCoCardHtml(c) + '</th>';
  });
  // [v1.28.4] THE MEDIANA DO SETOR COLUMN — one extra column AFTER the
  // companies ("each row against the sector, not just the compared
  // tickers"): the reference is the FIRST compared company's sector;
  // the cells start as quiet placeholders and fill progressively when
  // the medians payload lands (cmpLoadMedians — the grid itself renders
  // immediately from the fast comparison payload).
  html += '<th class="cmp-med-th" scope="col" id="cmp-med-th">' +
    '<span class="cmp-med-title">Mediana do Setor</span>' +
    '<span class="cmp-med-sector" id="cmp-med-sector">' +
    (data.companies[0] && data.companies[0].sector
      ? esc(data.companies[0].sector) : 'setor de ' +
      esc((data.companies[0] || {}).ticker || '')) + '</span></th>';
  html += '</tr></thead><tbody>';
  data.groups.forEach(function(g) {
    html += '<tr class="cmp-group"><td colspan="' + (n + 2) + '">' + esc(g.name) + '</td></tr>';
    g.rows.forEach(function(row) {
      html += '<tr><th scope="row" class="cmp-rowlabel" title="' + esc(row.tip || '') + '">' +
        esc(row.label) + (row.tip ? ' <span class="cmp-info" aria-hidden="true">ⓘ</span>' : '') +
        '</th>';
      row.values.forEach(function(v, i) {
        var isBest = row.best && row.best.indexOf(i) >= 0;
        // [v1.28.3] The Última Cotação row's cells wear the
        // price-band pills (server-computed row.pills — one per cell,
        // None where there's no price); every other metric row stays
        // plain (the scheme is for MAIN prices, and this row IS the
        // price row).
        // [v1.28.8] The four fundamentalist rows (Div Yield, Payout,
        // ROE, ROA) wear the user's new range chips — row.chips, one
        // {bg, color, range} per cell straight from skills/_colors/
        // payout · divyield · profitability (the Google-Sheets
        // palettes). The chip carries the value; the ✓ best-of-line
        // badge still rides beside it.
        var cellHtml;
        if (row.pills && row.pills[i]) {
          cellHtml = homePricePill(row.pills[i], v);
        } else if (row.chips && row.chips[i] && row.chips[i].bg) {
          cellHtml = '<span class="dpa-chip" style="background:' + safeColor(row.chips[i].bg) +
            ';color:' + safeColor(row.chips[i].color) + '" title="Faixa de ' + esc(row.label) +
            ': ' + valEsc(row.chips[i].range || '') + '">' + esc(v) + '</span>';
        } else {
          cellHtml = esc(v);
        }
        html += '<td class="cmp-cell' + (isBest ? ' cmp-best' : '') + '">' + cellHtml +
          (isBest ? ' <span class="cmp-bestbadge" title="melhor da linha">✓</span>' : '') +
          '</td>';
      });
      // the mediana cell — keyed by row label so the progressive
      // fill can find it (data-cmp-med="P/L").
      html += '<td class="cmp-cell cmp-med-cell" data-cmp-med="' + esc(row.label) + '">' +
        '<span class="cmp-med-pending">…</span></td>';
      html += '</tr>';
    });
  });
  html += '</tbody></table></div>' +
    '<p class="cmp-legend">✓ = melhor valor da linha entre as empresas comparadas ' +
    '(múltiplos, cotação e endividamento menores; rentabilidade, ' +
    'rendimento, crescimento, tamanho e demonstrativos anuais maiores). ' +
    '<span id="cmp-med-note" class="cmp-med-note">A coluna Mediana do Setor ' +
    'compara cada linha com o setor inteiro — calculando…</span></p>';
  return html;
}

// ── [v1.28.4] the Mediana do Setor fill — one progressive fetch ──
// The reference is the FIRST compared ticker (the column header names
// its sector). The first build of a big sector computes every company
// (minutes, the screener's lesson) — the fetch is quiet (the cells'
// placeholders pulse), it is CANCELED by a new comparison / by
// Cancelar (cmpMedStop), and its answer only fills the cells while it
// still owns the pane (the seq ticket — the cmpLoad rule).
var cmpMedSeq = 0;
var cmpMedAbort = null;

function cmpMedStop() {
  cmpMedSeq++;
  if (cmpMedAbort) { try { cmpMedAbort.abort(); } catch (e) { /* noop */ } cmpMedAbort = null; }
}

function cmpLoadMedians() {
  var ref = cmpState.tickers[0];
  if (!ref) return;
  var seq = ++cmpMedSeq;
  if (cmpMedAbort) { try { cmpMedAbort.abort(); } catch (e) { /* noop */ } }
  var ac = (typeof AbortController !== 'undefined') ? new AbortController() : null;
  cmpMedAbort = ac;
  fetch('/api/webui/tools/comparison/medians?ticker=' +
        encodeURIComponent(ref) + '&_t=' + Date.now(),
        ac ? { signal: ac.signal } : undefined)
    .then(function(r) { return r.json(); })
    .then(function(data) {
      if (seq !== cmpMedSeq) return;  // superseded — a newer comparison owns the pane
      if (cmpMedAbort === ac) cmpMedAbort = null;
      var note = document.getElementById('cmp-med-note');
      var sectorEl = document.getElementById('cmp-med-sector');
      if (!data || data.status !== 'ok') {
        // the column degrades to "—" — the comparison itself stands
        var pend = document.querySelectorAll('.cmp-med-cell .cmp-med-pending');
        Array.prototype.forEach.call(pend, function(el) { el.textContent = '—'; });
        if (note) note.textContent = '';
        return;
      }
      if (sectorEl) {
        sectorEl.textContent = data.sector + ' · ' + data.company_count +
          ' empresa' + (data.company_count > 1 ? 's' : '');
      }
      Array.prototype.forEach.call(
        document.querySelectorAll('.cmp-med-cell'), function(cell) {
          var label = cell.getAttribute('data-cmp-med') || '';
          var m = (data.medians || {})[label];
          // [v1.28.8] the four fundamentalist rows' medians wear the
          // same range chip as the company cells (the payload carries
          // m.chip server-side, from the same skills/_colors schemes).
          if (m && m.chip && m.chip.bg) {
            cell.innerHTML = '<span class="dpa-chip" style="background:' + safeColor(m.chip.bg) +
              ';color:' + safeColor(m.chip.color) + '" title="Faixa de ' + esc(label) +
              ': ' + valEsc(m.chip.range || '') + '">' + esc(m.fmt) + '</span>';
          } else {
            cell.textContent = m ? m.fmt : '—';
          }
        });
      if (note) {
        note.textContent = 'A coluna Mediana do Setor compara cada linha com ' +
          'as ' + data.company_count + ' empresas do setor de ' +
          (data.ticker || '') + '.';
      }
    })
    .catch(function(err) {
      if (seq !== cmpMedSeq) return;  // superseded — stay quiet
      if (cmpMedAbort === ac) cmpMedAbort = null;
      if (ac && err && err.name === 'AbortError') return;
      var pend = document.querySelectorAll('.cmp-med-cell .cmp-med-pending');
      Array.prototype.forEach.call(pend, function(el) { el.textContent = '—'; });
      var note = document.getElementById('cmp-med-note');
      if (note) note.textContent = '';
    });
}

// ── the charts ──
//
// The standard app range bar (Tudo/10A/5A/1A/6M/3M/1M — the same
// pills every other chart carries). Long ranges read the month-end
// series; 1A and shorter read the daily one (month-ends are too
// coarse for a 1M window: two points).
var CMP_RANGES = ['Tudo', '10A', '5A', '1A', '6M', '3M', '1M'];

function cmpRangeDaily(range) {
  return range === '1A' || range === '6M' || range === '3M' || range === '1M';
}

function cmpRangeCutoff(range, daily) {
  // ISO cutoff for the window (YYYY-MM-DD on daily, YYYY-MM monthly;
  // null = Tudo). ISO dates compare lexicographically. Built from
  // LOCAL calendar parts — toISOString() shifts the day/month back on
  // any TZ ahead of UTC (the 5A pill leaked one extra month there).
  var now = new Date();
  var p2 = function(n) { return (n < 10 ? '0' : '') + n; };
  if (daily) {
    var days = { '1A': 365, '6M': 183, '3M': 92, '1M': 31 }[range] || 0;
    var d = new Date(now.getTime() - days * 86400000);
    return d.getFullYear() + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate());
  }
  var months = { '10A': 120, '5A': 60 }[range] || 0;
  if (!months) return null;
  var m = new Date(now.getFullYear(), now.getMonth() - months, 1);
  return m.getFullYear() + '-' + p2(m.getMonth() + 1);
}

function cmpWindow(points, cutoff) {
  // points: [{date, close}, …] — the service's price_hist contract
  // ("date" carries YYYY-MM-DD on the daily series, YYYY-MM on the
  // month-ends; both slice lexicographically). A stale series shorter
  // than the window degrades to its last point.
  if (!cutoff) return points;
  for (var i = 0; i < points.length; i++) {
    if (String(points[i].date) >= cutoff) return points.slice(i);
  }
  return points.slice(-1);
}

function cmpRangeBarHtml(active, handler) {
  var html = '';
  CMP_RANGES.forEach(function(r) {
    html += '<button type="button" class="cmp-range-btn' +
      (active === r ? ' active' : '') + '" data-range="' + r +
      '" onclick="' + handler + '(this)">' + r + '</button>';
  });
  return html;
}

// ── Cotação Histórica — one mini chart per company, ABOVE the grid ──

function cmpHistHtml(data) {
  var html = '<div class="cmp-chartcard cmp-hist-card">' +
    '<div class="cmp-chart-head"><div class="cmp-chart-title">Cotação Histórica</div>' +
    '<div class="cmp-range-bar" role="group" aria-label="Período da cotação">' +
    cmpRangeBarHtml(cmpState.histRange, 'cmpHistRange') + '</div></div>' +
    '<p class="cmp-chart-desc">Fechamentos de cada empresa no período selecionado ' +
    '— mensais nos períodos longos, diários nos curtos.</p>' +
    '<div class="cmp-hist-grid" style="--n:' + data.companies.length + '">';
  data.companies.forEach(function(c) {
    html += '<div class="cmp-hist-cell">' +
      '<div class="cmp-hist-head">' +
      '<span class="cmp-dot" style="background:' + safeColor(c.color, '#0d9488') + '"></span>' +
      '<span class="cmp-hist-tk">' + esc(c.ticker) + '</span>' +
      '</div>' +
      '<div class="cmp-hist-chart"><canvas id="cmp-hist-' + esc(c.ticker) + '"></canvas>' +
      '<div class="cmp-hist-none" id="cmp-hist-none-' + esc(c.ticker) + '" hidden>sem cotações no período</div></div>' +
      '</div>';
  });
  html += '</div></div>';
  return html;
}

window.cmpHistRange = function(btn) {
  var bar = btn.parentNode;
  Array.prototype.forEach.call(bar.querySelectorAll('.cmp-range-btn'), function(b) {
    b.classList.remove('active');
  });
  btn.classList.add('active');
  cmpState.histRange = btn.getAttribute('data-range') || '1A';
  cmpMountHist();
};

function cmpMountHist() {
  var data = cmpState.data;
  if (!data || !data.price_hist) return;
  var daily = cmpRangeDaily(cmpState.histRange);
  var src = (data.price_hist[daily ? 'daily' : 'monthly']) || {};
  var cutoff = cmpRangeCutoff(cmpState.histRange, daily);
  data.companies.forEach(function(c) {
    var canvas = document.getElementById('cmp-hist-' + c.ticker);
    if (!canvas) return;
    var noneEl = document.getElementById('cmp-hist-none-' + c.ticker);
    var pts = cmpWindow(src[c.ticker] || [], cutoff);
    destroyChartsIn(canvas);
    // [v1.28.1] the period-% chip is GONE ("not really needed") — the
    // card is just the line now; the Desempenho base-100 chart owns the
    // period comparison story.
    if (pts.length < 2) {
      // nothing to draw — say so, don't show a void. The inline display
      // matters: Chart.js stamps display:block on every canvas it owns,
      // and an inline style BEATS the hidden attribute (the v1.21 fix 3
      // lesson — attribute hiding loses to any explicit display).
      canvas.hidden = true;
      canvas.style.display = 'none';
      if (noneEl) noneEl.hidden = false;
      return;
    }
    canvas.hidden = false;
    canvas.style.display = '';
    if (noneEl) noneEl.hidden = true;
    renderValChart(canvas, {
      type: 'line',
      data: {
        labels: pts.map(function(p) { return String(p.date); }),
        datasets: [{
          label: c.ticker,
          data: pts.map(function(p) { return p.close; }),
          borderColor: safeColor(c.color, '#0d9488'),
          backgroundColor: safeColor(c.color, '#0d9488') + '22',
          fill: true, pointRadius: 0, pointHitRadius: 6
        }]
      },
      options: { scales: { y: { title: { text: 'R$' } } } }
    });
  });
}

function cmpChartsHtml(data) {
  // Performance first (with the range pills), then the server configs.
  var html = '<div class="cmp-chartcard cmp-perf-card">' +
    '<div class="cmp-chart-head"><div class="cmp-chart-title">Desempenho — Base 100</div>' +
    '<div class="cmp-range-bar" role="group" aria-label="Período do desempenho">' +
    cmpRangeBarHtml(cmpState.perfRange, 'cmpPerfRange') + '</div></div>' +
    '<p class="cmp-chart-desc">Cada ação normalizada para 100 no início do ' +
    'período selecionado — fechamentos mensais nos períodos longos, ' +
    'diários nos curtos.</p>' +
    '<div class="chart-container"><canvas id="cmp-chart-perf"></canvas></div></div>';

  html += '<div class="cmp-chartgrid">';
  (data.charts || []).forEach(function(ch) {
    html += '<div class="cmp-chartcard">' +
      '<div class="cmp-chart-head"><div class="cmp-chart-title">' + esc(ch.title) + '</div></div>' +
      (ch.desc ? '<p class="cmp-chart-desc">' + esc(ch.desc) + '</p>' : '') +
      '<div class="chart-container"><canvas id="cmp-chart-' + esc(ch.id) + '"></canvas></div>' +
      '</div>';
  });
  html += '</div>';
  return html;
}

window.cmpPerfRange = function(btn) {
  var bar = btn.parentNode;
  Array.prototype.forEach.call(bar.querySelectorAll('.cmp-range-btn'), function(b) {
    b.classList.remove('active');
  });
  btn.classList.add('active');
  cmpState.perfRange = btn.getAttribute('data-range') || '1A';
  cmpMountPerf();
};

function cmpPerfCd() {
  var data = cmpState.data;
  if (!data || !data.price_hist) return null;
  var daily = cmpRangeDaily(cmpState.perfRange);
  var src = (data.price_hist[daily ? 'daily' : 'monthly']) || {};
  var cutoff = cmpRangeCutoff(cmpState.perfRange, daily);
  // union axis: each company keeps its own dates; dates only one
  // company has render as gaps (null) for the others
  var seen = {};
  var labels = [];
  data.companies.forEach(function(c) {
    cmpWindow(src[c.ticker] || [], cutoff).forEach(function(p) {
      var l = String(p.date);
      if (!seen[l]) { seen[l] = true; labels.push(l); }
    });
  });
  labels.sort();
  if (!labels.length) return null;
  var datasets = [];
  data.companies.forEach(function(c) {
    var pts = cmpWindow(src[c.ticker] || [], cutoff);
    if (pts.length < 2) return;               // no line to draw in window
    var byLbl = {};
    pts.forEach(function(p) { byLbl[String(p.date)] = p.close; });
    var base = null;
    for (var i = 0; i < labels.length; i++) {
      if (byLbl[labels[i]] !== undefined) { base = byLbl[labels[i]]; break; }
    }
    if (base === null || !isFinite(base) || base <= 0) return;  // no data in window
    datasets.push({
      label: c.ticker,
      data: labels.map(function(l) {
        var v = byLbl[l];
        return v === undefined ? null : Math.round(v / base * 1000) / 10;
      }),
      borderColor: safeColor(c.color, '#0d9488'),
      backgroundColor: safeColor(c.color, '#0d9488') + '20',
      pointRadius: 0, pointHitRadius: 6
    });
  });
  if (!datasets.length) return null;
  return {
    type: 'line',
    data: { labels: labels, datasets: datasets },
    options: { scales: { y: { title: { text: 'base 100' } } } }
  };
}

function cmpMountPerf() {
  var canvas = document.getElementById('cmp-chart-perf');
  if (!canvas) return;
  destroyChartsIn(canvas);
  var cd = cmpPerfCd();
  if (cd) renderValChart(canvas, cd);
}

function cmpMountCharts(box, data) {
  (data.charts || []).forEach(function(ch) {
    var canvas = document.getElementById('cmp-chart-' + ch.id);
    if (canvas) renderValChart(canvas, ch.cd);
  });
  cmpMountHist();
  cmpMountPerf();
}

// ═══════════════════════════════════════════════════════════════════
// SCREENER — the Ferramentas tab's second tool [WebUI v1.28].
//
// ONE ticker screened against its whole SECTOR: the sector-median KPI
// row + the Cotação Histórica card (the comparison tool's range-bar
// machinery, subject only) + the sector table (one class per company,
// P/L cheapest-first, the subject row highlighted) + the P/L and ROE
// position charts (server configs — the subject in amber, the median
// as a dashed line) + the Meu Valor × Mediana verdict table (cheap /
// expensive for multiples and leverage, above / below for quality)
// and its grouped-bars chart.
//
// The picker reuses the comparison search endpoint (same bridge-DB
// search, JSON) with its own single-selection state. The deep link is
// ?s=PETR4 (the comparison's ?t= survives alongside — both sync
// through URLSearchParams, each touching only its own key).
//
// Payload: GET /api/webui/tools/screener?ticker=… (webui/services/
// screener.py — payload-cached on the composite fingerprint of every
// sector company + the peer list; the first build computes the whole
// sector and can take a few seconds — the loading line says so).
// ═══════════════════════════════════════════════════════════════════

var scrState = { ticker: '', histRange: '1A', data: null,
                activeIdx: -1, sortKey: 'p_l', sortDir: 'asc',
                // [v1.28.4] the sector-table range filters (min–max
                // bounds as typed — strings; '' = no bound)
                filter: { plMin: '', plMax: '', dyMin: '', dyMax: '',
                          mcMin: '', mcMax: '' } };

window.scrFocusPicker = function() {
  var el = document.getElementById('scr-search');
  if (el) el.focus();
};

function initScreener() {
  var input = document.getElementById('scr-search');
  var drop = document.getElementById('scr-dropdown');
  // [WebUI 2.0] element-scoped guard (was scrState.booted — the
  // no-reload navigation would leave a revisited screener dead); the
  // module state survives the swap, so the screen in progress
  // restores on the way back.
  if (!input || !drop || input._booted) return;
  input._booted = true;

  // Deep link: ?s=PETR4 — boots the screen and switches the family
  // pill (the click drives Alpine's family state, same as a user tap).
  var bootTk = '';
  try {
    bootTk = (new URLSearchParams(window.location.search).get('s') || '')
      .trim().toUpperCase();
  } catch (e) { /* noop */ }
  if (/^[A-Z0-9]{4,6}$/.test(bootTk)) {
    scrState.ticker = bootTk;
    try {
      var pill = document.getElementById('family-pill-screener');
      if (pill) pill.click();
    } catch (e) { /* noop */ }
  }

  var debounce = null;
  input.addEventListener('input', function() {
    clearTimeout(debounce);
    // [v2.0.13] abort the in-flight search on EVERY input change (the
    // same openai 2.1 fix — see the backtest picker's comment).
    if (drop._searchAbort) { try { drop._searchAbort.abort(); } catch (e) {} }
    var q = input.value.trim();
    if (!q) { scrDropHide(drop); return; }
    debounce = setTimeout(function() { scrDropSearch(drop, q); }, 250);
  });
  input.addEventListener('keydown', function(ev) {
    var items = drop._items || [];
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
      if (!items.length) return;
      ev.preventDefault();
      scrState.activeIdx = ev.key === 'ArrowDown'
        ? Math.min(scrState.activeIdx + 1, items.length - 1)
        : Math.max(scrState.activeIdx - 1, 0);
      scrDropRender(drop);
    } else if (ev.key === 'Enter') {
      ev.preventDefault();
      var tk = (scrState.activeIdx >= 0 && items[scrState.activeIdx])
        ? items[scrState.activeIdx].ticker
        : input.value.trim().toUpperCase();
      if (tk) { scrSetTicker(tk); input.value = ''; scrDropHide(drop); }
    } else if (ev.key === 'Escape') {
      scrDropHide(drop);
    }
  });
  // Click outside closes the dropdown — ONE listener per process
  // ([WebUI 2.0] fresh query per click — the current dropdown after a
  // no-reload navigation is a different node than the one this
  // closure captured at first boot).
  if (!window._scrDocClickWired) {
    window._scrDocClickWired = true;
    document.addEventListener('click', function(ev) {
      var d = document.getElementById('scr-dropdown');
      if (d && !d.hidden && d.parentNode && !d.parentNode.contains(ev.target)) {
        scrDropHide(d);
      }
    });
  }

  // [v1.28.1] the sector table's sort — ONE delegated listener on the
  // result box (the table re-renders on every sort/screen; per-th
  // listeners would need re-binding every time).
  var scrBox = document.getElementById('scr-result');
  if (scrBox) {
    scrBox.addEventListener('click', function(ev) {
      var th = ev.target && ev.target.closest ? ev.target.closest('th.scr-sortable') : null;
      if (!th) return;
      scrSortBy(th.getAttribute('data-scrsort') || '');
    });
  }

  if (scrState.ticker) scrLoad(); else scrShowEmpty();
}

// ── the picker dropdown (same search endpoint as the comparison) ──

function scrDropSearch(drop, q) {
  // [v2.0.12] same abort guard as the comparison picker (qwen's
  // roadmap item): a superseded flight's late response is dropped at
  // the network, not painted over the newer one.
  if (drop._searchAbort) { try { drop._searchAbort.abort(); } catch (e) {} }
  drop._searchAbort = (typeof AbortController !== 'undefined')
    ? new AbortController() : null;
  fetch('/api/webui/tools/comparison/search?q=' + encodeURIComponent(q),
        drop._searchAbort ? { signal: drop._searchAbort.signal } : {})
    .then(function(r) { return r.json(); })
    .then(function(d) {
      var items = (d && d.results) || [];
      if (!items.length) {
        drop._items = null; scrState.activeIdx = -1;
        drop.hidden = true;
        return;
      }
      drop._items = items;
      scrState.activeIdx = -1;
      scrDropRender(drop);
    })
    .catch(function(err) {
      if (err && err.name === 'AbortError') return;
      scrDropHide(drop);
    });
}

function scrDropRender(drop) {
  var items = drop._items || [];
  var current = scrState.ticker;
  var html = '';
  items.forEach(function(it, i) {
    var isCur = it.ticker === current;
    html += '<button type="button" class="cmp-drop-item' +
      (i === scrState.activeIdx ? ' active' : '') + (isCur ? ' added' : '') +
      '" data-tk="' + esc(it.ticker) + '">' +
      '<span class="cmp-drop-tk">' + esc(it.ticker) + '</span>' +
      '<span class="cmp-drop-name">' + esc(it.name || '') + '</span>' +
      (isCur ? '<span class="cmp-drop-added">no screener</span>' : '') +
      '</button>';
  });
  drop.innerHTML = html;
  drop.hidden = false;
  Array.prototype.forEach.call(drop.querySelectorAll('.cmp-drop-item'), function(btn) {
    btn.addEventListener('click', function() {
      var input = document.getElementById('scr-search');
      scrSetTicker(btn.getAttribute('data-tk') || '');
      if (input) input.value = '';
      scrDropHide(drop);
    });
  });
}

function scrDropHide(drop) {
  drop.hidden = true;
  drop._items = null;
  scrState.activeIdx = -1;
}

function scrSetTicker(tk) {
  tk = String(tk || '').trim().toUpperCase();
  // Same B3 shape the server validates — anything from the dropdown or
  // free typing must match before it reaches the API.
  if (!/^[A-Z0-9]{4,6}$/.test(tk) || tk === scrState.ticker) return;
  scrState.ticker = tk;
  scrSyncUrl();
  scrLoad();
}

window.scrClear = function() {
  scrState.ticker = '';
  scrSyncUrl();
  scrShowEmpty();
  scrFocusPicker();
};

function scrSyncUrl() {
  // Only THIS tool's ?s= key is rewritten — the comparison's ?t= deep
  // link (and anything else) survives.
  try {
    var url = new URL(window.location.href);
    if (scrState.ticker) {
      url.searchParams.set('s', scrState.ticker);
    } else {
      url.searchParams.delete('s');
    }
    // [v2.0.7] keep the current entry's history STATE (the tools used to
    // wipe it to '' — the deep-nav popstate marker died on every picker
    // change and back/forward fell to the dead path).
    window.history.replaceState(history.state, '', url.pathname + url.search);
  } catch (e) { /* noop */ }
}

function scrShowEmpty() {
  var box = document.getElementById('scr-result');
  if (!box) return;
  destroyChartsIn(box);
  scrState.data = null;
  box.innerHTML =
    '<div class="cmp-empty">' +
    '<div class="cmp-empty-icon">🎯</div>' +
    '<p class="cmp-empty-title">Escolha um ticker para peneirar o setor</p>' +
    '<p class="cmp-empty-hint">Informe o ticker acima. O screener encontra ' +
    'todas as empresas do setor, calcula as medianas (P/L, P/VPA, EV/EBITDA, ' +
    'ROE, Div Yield…) e mostra onde a empresa está: mais barata ou mais cara ' +
    'que o setor, melhor ou pior em rentabilidade, margens e dividendos — ' +
    'uma linha por métrica com o veredito.</p></div>';
}

// [v1.28.2] STALE-RESPONSE GUARD + CANCELAR — the screener's first pass
// runs minutes; switching tickers mid-flight used to let ticker A's late
// answer overwrite B's cached screen (and kill B's elapsed timer). Every
// load takes a ticket (scrReqSeq); a response only touches the pane while
// it still holds the LATEST ticket. scrAbort also kills the superseded
// request's socket — Cancelar uses the same lever on purpose.
var scrReqSeq = 0;
var scrAbort = null;

function scrLoad() {
  var box = document.getElementById('scr-result');
  if (!box) return;
  var seq = ++scrReqSeq;
  if (scrAbort) { try { scrAbort.abort(); } catch (e) { /* noop */ } }
  var ac = (typeof AbortController !== 'undefined') ? new AbortController() : null;
  scrAbort = ac;
  destroyChartsIn(box);
  scrState.data = null;
  // [v1.28.4] a new sector = new bounds — the range filters reset with
  // the load (a P/L band chosen on one sector means nothing on the
  // next; the sortKey keeps its memory, the filter doesn't).
  scrState.filter = { plMin: '', plMax: '', dyMin: '', dyMax: '',
                      mcMin: '', mcMax: '' };
  // [v1.28.1] the shared loading card — the first pass on a big sector
  // computes EVERY company and can take minutes (a real POMO4 run took
  // 123s); the elapsed counter + the "why" hint keep the wait legible
  // (the ask: "while its loading it should display some message to say
  // its carregando"). [v1.28.2] the card now carries a Cancelar button.
  box.innerHTML = toolLoadingHtml('scr-load',
    'Peneirando ' + esc(scrState.ticker) + ' contra o setor',
    'Cada empresa do setor é calculada na primeira vez — em setores ' +
    'grandes a primeira análise pode levar alguns minutos. As próximas ' +
    'visitas ficam pré-calculadas (⚡).', 'scrCancel()');
  toolLoadingStart('scr-load');
  fetch('/api/webui/tools/screener?ticker=' +
        encodeURIComponent(scrState.ticker) +
        '&_t=' + Date.now(), ac ? { signal: ac.signal } : undefined)
    .then(function(r) { return r.json(); })
    .then(function(data) {
      if (seq !== scrReqSeq) return;  // superseded — a newer ticker owns the pane
      if (scrAbort === ac) scrAbort = null;
      toolLoadingStop('scr-load');
      if (!data || data.status !== 'ok') {
        box.innerHTML = '<div class="error">' +
          esc((data && data.error) || 'falha no screener') + '</div>' +
          '<p class="scr-back"><button type="button" class="cmp-range-btn" ' +
          'onclick="scrClear()">← escolher outro ticker</button></p>';
        return;
      }
      scrState.data = data;
      scrRender(box, data);
    })
    .catch(function(err) {
      if (seq !== scrReqSeq) return;  // superseded / canceled — stay quiet
      if (scrAbort === ac) scrAbort = null;
      toolLoadingStop('scr-load');
      if (ac && err && err.name === 'AbortError') return;  // Cancelar owns the UI
      box.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>' +
        '<p class="scr-back"><button type="button" class="cmp-range-btn" ' +
        'onclick="scrClear()">← escolher outro ticker</button></p>';
    });
}

// [v1.28.2] Cancelar — kills the WAIT, not the work: the fetch aborts
// and the pane rests, while the server finishes the sector build and
// caches it (the retry picks up the ⚡ payload when it's ready).
window.scrCancel = function() {
  scrReqSeq++;  // the in-flight answer, if any, is stale from this moment
  if (scrAbort) { try { scrAbort.abort(); } catch (e) { /* noop */ } scrAbort = null; }
  toolLoadingStop('scr-load');
  var box = document.getElementById('scr-result');
  if (!box) return;
  destroyChartsIn(box);
  box.innerHTML =
    '<div class="cmp-empty">' +
    '<p class="cmp-empty-title">Análise cancelada.</p>' +
    '<p class="cmp-empty-hint">O servidor continua calculando o setor em ' +
    'segundo plano — quando terminar, a análise de ' + esc(scrState.ticker) +
    ' sai pré-calculada (⚡).</p>' +
    '<p class="scr-back"><button type="button" class="cmp-range-btn" ' +
    'onclick="scrRetry()">analisar ' + esc(scrState.ticker) + ' novamente</button> ' +
    '<button type="button" class="cmp-range-btn" ' +
    'onclick="scrClear()">← escolher outro ticker</button></p></div>';
};

window.scrRetry = function() { scrLoad(); };

function scrRender(box, data) {
  var html = scrHeadHtml(data);
  html += scrKpisHtml(data);
  html += scrHistHtml(data);
  html += scrTableHtml(data);
  html += scrChartsHtml(data);
  html += scrVsHtml(data);
  if (data.cache_note) {
    html += '<p class="fin-cache-note"><span class="fin-cache-bolt">⚡</span> ' +
      esc(data.cache_note) + '</p>';
  }
  if (data.errors && data.errors.length) {
    html += '<p class="cmp-errors">⚠️ ' + esc(data.errors.join(' · ')) + '</p>';
  }
  box.innerHTML = html;
  scrMountCharts(box, data);
}

// ── the subject header ──

function scrHeadHtml(data) {
  var varHtml = (data.var_day === null || data.var_day === undefined)
    ? '' : ' <span class="cmp-co-var">' + fmtPctColored(data.var_day) + '</span>';
  // [v1.28.4] CROSS-TOOL — the head carries the jump into the other
  // tools (⏪ simular no Backtest · ⚖ comparar) beside "trocar ticker"
  // — the analysis flow continues without retyping the ticker.
  return '<div class="scr-head">' +
    '<div class="scr-head-main">' +
    '<div class="scr-head-tk">' + esc(data.ticker) + '</div>' +
    '<div class="scr-head-name" title="' + esc(data.name || data.ticker) + '">' +
    esc(data.name || data.ticker) + '</div>' +
    (data.sector ? '<div class="scr-head-sector">' + esc(data.sector) +
     ' · ' + data.company_count + ' empresa' + (data.company_count > 1 ? 's' : '') +
     '</div>' : '') +
    '</div>' +
    '<div class="scr-head-side">' +
    '<div class="scr-head-price">' + fmtBRL(data.price) + varHtml + '</div>' +
    (data.price_date ? '<div class="scr-head-date">' + esc(data.price_date) + '</div>' : '') +
    '<div class="scr-head-tools">' +
    '<button type="button" class="cmp-range-btn" title="Simular ' + esc(data.ticker) +
    ' no Backtest" onclick="toolOpenBacktest(\'' + esc(data.ticker) + '\')">⏪ simular no Backtest</button>' +
    '<button type="button" class="cmp-range-btn" title="Adicionar ' + esc(data.ticker) +
    ' à comparação" onclick="toolCompare(\'' + esc(data.ticker) + '\')">⚖ comparar</button>' +
    '<button type="button" class="cmp-range-btn scr-head-x" title="Escolher outro ticker"' +
    ' onclick="scrClear()">trocar ticker</button>' +
    '</div>' +
    '</div></div>';
}

// ── the sector-median KPI row (plain values — no pos/neg coloring:
// a median is a reference, not a good/bad number) ──

function scrKpisHtml(data) {
  var html = '<div class="kpi-grid scr-kpis">';
  (data.kpis || []).forEach(function(k) {
    html += '<div class="kpi-card">' +
      '<div class="kpi-label">' + esc(k.label) + '</div>' +
      '<div class="kpi-value">' + esc(k.value) + '</div></div>';
  });
  return html + '</div>';
}

// ── the Cotação Histórica card (the comparison range machinery,
//    subject only) ──

function scrHistHtml(data) {
  return '<div class="cmp-chartcard scr-hist-card">' +
    '<div class="cmp-chart-head"><div class="cmp-chart-title">Cotação Histórica — ' +
    esc(data.ticker) + '</div>' +
    '<div class="cmp-range-bar" role="group" aria-label="Período da cotação">' +
    cmpRangeBarHtml(scrState.histRange, 'scrHistRange') + '</div></div>' +
    '<p class="cmp-chart-desc">Fechamentos no período selecionado — mensais ' +
    'nos períodos longos, diários nos curtos.</p>' +
    '<div class="scr-hist-chart"><canvas id="scr-hist"></canvas>' +
    '<div class="cmp-hist-none" id="scr-hist-none" hidden>sem cotações no período</div></div>' +
    '</div>';
}

window.scrHistRange = function(btn) {
  var bar = btn.parentNode;
  Array.prototype.forEach.call(bar.querySelectorAll('.cmp-range-btn'), function(b) {
    b.classList.remove('active');
  });
  btn.classList.add('active');
  scrState.histRange = btn.getAttribute('data-range') || '1A';
  scrMountHist();
};

function scrMountHist() {
  var data = scrState.data;
  if (!data || !data.price_hist) return;
  var canvas = document.getElementById('scr-hist');
  if (!canvas) return;
  var noneEl = document.getElementById('scr-hist-none');
  var daily = cmpRangeDaily(scrState.histRange);
  var src = (data.price_hist[daily ? 'daily' : 'monthly'] || {})[data.ticker] || [];
  var cutoff = cmpRangeCutoff(scrState.histRange, daily);
  var pts = cmpWindow(src, cutoff);
  destroyChartsIn(canvas);
  // [v1.28.1] the period-% chip is GONE ("there is some % number on each
  // chart bottom left corner… not really needed") — just the line.
  if (pts.length < 2) {
    // nothing to draw — say so, don't show a void (the v1.21 fix 3
    // lesson: an inline display beats the hidden attribute).
    canvas.hidden = true;
    canvas.style.display = 'none';
    if (noneEl) noneEl.hidden = false;
    return;
  }
  canvas.hidden = false;
  canvas.style.display = '';
  if (noneEl) noneEl.hidden = true;
  renderValChart(canvas, {
    type: 'line',
    data: {
      labels: pts.map(function(p) { return String(p.date); }),
      datasets: [{
        label: data.ticker,
        data: pts.map(function(p) { return p.close; }),
        borderColor: '#0d9488',
        backgroundColor: '#0d948822',
        fill: true, pointRadius: 0, pointHitRadius: 6
      }]
    },
    options: { scales: { y: { title: { text: 'R$' } } } }
  });
}

// ── the sector table (one class per company, P/L cheapest-first) ──
//
// [v1.28.1] SORTABLE + RANKED, the user's two asks: "not possible to
// sort the info on headers" and "doesnt display with green V and
// background the best one for each type like comparison". Every header
// is a sort button (click → toggle asc/desc; the active column carries
// ▲/▼; missing values always last), and every metric column paints the
// best value green with ✓ — the comparison grid's convention, applied
// per COLUMN here: multiples and the share price rank min (cheapest),
// everything else ranks max. The *_raw numbers the payload now ships
// drive both (no PT-BR string re-parsing); ties share the ✓, and a
// column needs 2+ eligible values to rank at all (a lone value can't
// win a comparison — the comparison grid rule).

var SCR_COLS = [
  { key: 'price',       raw: 'price_raw',       label: 'Preço',       dir: 'min' },
  { key: 'market_cap',  raw: 'mktcap_raw',      label: 'Market Cap',  dir: 'max' },
  { key: 'p_l',         raw: 'p_l_raw',         label: 'P/L',         dir: 'min', pos: true },
  { key: 'p_vpa',       raw: 'p_vpa_raw',       label: 'P/VPA',       dir: 'min', pos: true },
  { key: 'ev_ebitda',   raw: 'ev_ebitda_raw',   label: 'EV/EBITDA',   dir: 'min', pos: true },
  { key: 'roe',         raw: 'roe_raw',         label: 'ROE',         dir: 'max' },
  { key: 'dy',          raw: 'dy_raw',          label: 'Div Yield',   dir: 'max' },
  { key: 'receita',     raw: 'receita_raw',     label: 'Receita Líq.', dir: 'max', fin: true },
  { key: 'ebitda',      raw: 'ebitda_raw',      label: 'EBITDA',      dir: 'max', fin: true },
  { key: 'marg_ebitda', raw: 'marg_ebitda_raw', label: 'Marg. EBITDA', dir: 'max' },
  { key: 'cresc',       raw: 'cresc_raw',       label: 'Cresc. Rec.', dir: 'max' }
];

function _scrCol(key) {
  var col = null;
  SCR_COLS.forEach(function(c) { if (c.key === key) col = c; });
  return col;
}

function _scrSortTh(key, label, extraCls) {
  var active = scrState.sortKey === key;
  return '<th class="scr-sortable' + (extraCls ? ' ' + extraCls : '') +
    (active ? ' is-active' : '') + '" data-scrsort="' + esc(key) +
    '" scope="col" title="ordenar por ' + esc(label) + '">' + esc(label) +
    '<span class="scr-sort-ind" aria-hidden="true">' +
    (active ? (scrState.sortDir === 'asc' ? '▲' : '▼') : '↕') + '</span></th>';
}

function scrSortedRows(data) {
  var rows = (data.table || []).slice();
  var key = scrState.sortKey;
  var col = _scrCol(key);
  var dir = scrState.sortDir === 'desc' ? -1 : 1;
  var num = function(r) {
    var v = col ? r[col.raw] : null;
    if (v === null || v === undefined || isNaN(Number(v))) return null;
    return Number(v);
  };
  rows.sort(function(a, b) {
    // [v1.28.2] text sorts: explicit pt-BR collation (deterministic
    // across browsers/locales), and on the segmento column the missing
    // values ('' → rendered '—') go LAST like every numeric column —
    // '' used to win ascending, putting the least-informative rows on
    // top of the table.
    if (key === 'ticker') return dir * String(a.ticker).localeCompare(String(b.ticker), 'pt-BR');
    if (key === 'segmento') {
      var sa = String(a.segmento || '').trim();
      var sb = String(b.segmento || '').trim();
      if (!sa && !sb) return 0;
      if (!sa) return 1;   // missing always last
      if (!sb) return -1;
      return dir * sa.localeCompare(sb, 'pt-BR');
    }
    var na = num(a), nb = num(b);
    if (na === null && nb === null) return 0;
    if (na === null) return 1;    // missing values always last
    if (nb === null) return -1;
    return dir * (na - nb);
  });
  return rows;
}

// best value per metric column → {colKey: [row indexes]} (ties share it)
function _scrBestMap(rows) {
  var best = {};
  SCR_COLS.forEach(function(col) {
    var eligible = [];
    rows.forEach(function(r, i) {
      var v = r[col.raw];
      if (v === null || v === undefined || isNaN(Number(v))) return;
      var n = Number(v);
      if (col.pos && n <= 0) return;  // a negative P/L is a loss, not a bargain
      eligible.push([i, n]);
    });
    if (eligible.length < 2) return;
    var target = eligible[0][1];
    eligible.forEach(function(e) {
      if (col.dir === 'min' ? e[1] < target : e[1] > target) target = e[1];
    });
    eligible.forEach(function(e) {
      if (e[1] === target) (best[col.key] = best[col.key] || []).push(e[0]);
    });
  });
  return best;
}

function _scrCell(r, i, best, key, extraCls) {
  var isBest = !!(best[key] && best[key].indexOf(i) >= 0);
  // [v1.28.3] The Preço column (the row's MAIN price) wears the
  // band pill (server-computed price_pill); every multiple stays plain.
  var inner = (key === 'price' && r.price_pill)
    ? homePricePill(r.price_pill, r[key])
    : esc(r[key]);
  return '<td class="' + (extraCls ? extraCls + ' ' : '') + 'scr-cell' +
    (isBest ? ' scr-best' : '') + '">' + inner +
    (isBest ? ' <span class="cmp-bestbadge" title="melhor da coluna">✓</span>' : '') +
    '</td>';
}

// ── [v1.28.4] the sector-table RANGE FILTERS ─────────────────────────
// P/L, Div Yield (%) and Market Cap (R$ bi) min–max bounds over the
// already-rendered sector table — pure client-side (the payload is on
// screen; a filter never refetches). The inputs debounce 400ms and
// re-render JUST the table card (the scrSortBy lever). Rules:
//   · an empty bound is no bound ("8–" = P/L ≥ 8);
//   · a row MISSING a filtered metric is OUT (a screener can't rank
//     what it can't read);
//   · the ★ subject row stays visible even when the filters exclude
//     it — the analysis is ABOUT it (the count line says when that
//     happened);
//   · the ✓ best-of-column re-ranks inside the FILTERED set (that is
//     what a screener is).
var SCR_FILTER_KEYS = ['plMin', 'plMax', 'dyMin', 'dyMax', 'mcMin', 'mcMax'];
var _scrFilterTimer = null;

// "8,5" (PT-BR comma) → 8.5; garbage/empty → null (no bound)
function _scrFilterNum(s) {
  s = String(s === null || s === undefined ? '' : s).trim().replace(',', '.');
  if (!s) return null;
  var v = Number(s);
  return isNaN(v) ? null : v;
}

function scrFilterActive() {
  return SCR_FILTER_KEYS.some(function(k) {
    return String(scrState.filter[k] || '').trim() !== '';
  });
}

// one row against the active bounds — [raw key, scale, minKey, maxKey]:
// DY ships a fraction (×100 → the input is in percentage points) and
// market cap ships R$ (÷1e9 → the input is in bi).
function _scrRowPasses(r, f) {
  var checks = [
    ['p_l_raw', 1, 'plMin', 'plMax'],
    ['dy_raw', 100, 'dyMin', 'dyMax'],
    ['mktcap_raw', 1 / 1e9, 'mcMin', 'mcMax']
  ];
  for (var i = 0; i < checks.length; i++) {
    var lo = _scrFilterNum(f[checks[i][2]]);
    var hi = _scrFilterNum(f[checks[i][3]]);
    if (lo === null && hi === null) continue;
    var raw = r[checks[i][0]];
    if (raw === null || raw === undefined || isNaN(Number(raw))) return false;
    var v = Number(raw) * checks[i][1];
    if (lo !== null && v < lo) return false;
    if (hi !== null && v > hi) return false;
  }
  return true;
}

// the visible rows: sorted, then filtered — with the subject pinned
// back in when the bounds exclude it.
function scrFilteredRows(data) {
  var rows = scrSortedRows(data);
  if (!scrFilterActive()) return { rows: rows, subjectOutside: false };
  var kept = rows.filter(function(r) {
    return _scrRowPasses(r, scrState.filter);
  });
  var subjectOutside = !kept.some(function(r) { return r.is_subject; });
  if (subjectOutside) {
    rows.forEach(function(r) { if (r.is_subject) kept.push(r); });
  }
  return { rows: kept, subjectOutside: subjectOutside };
}

function _scrFilterInput(fkey, ph) {
  return '<input type="text" inputmode="decimal" autocomplete="off" ' +
    'class="scr-filter-input" data-scrf="' + fkey + '" placeholder="' + ph +
    '" value="' + esc(scrState.filter[fkey] || '') + '" aria-label="filtro ' +
    ph + '" oninput="scrFilterInput(this)">';
}

function scrFilterBarHtml(visible, total, subjectOutside) {
  return '<div class="scr-filterbar">' +
    '<span class="scr-filter-label">🔎 Filtros</span>' +
    '<label class="scr-filter-group">P/L ' + _scrFilterInput('plMin', 'mín') +
    '–' + _scrFilterInput('plMax', 'máx') + '</label>' +
    '<label class="scr-filter-group">Div Yield % ' +
    _scrFilterInput('dyMin', 'mín') + '–' + _scrFilterInput('dyMax', 'máx') +
    '</label>' +
    '<label class="scr-filter-group">Market Cap (R$ bi) ' +
    _scrFilterInput('mcMin', 'mín') + '–' + _scrFilterInput('mcMax', 'máx') +
    '</label>' +
    (scrFilterActive()
      ? '<button type="button" class="cmp-range-btn" ' +
        'onclick="scrClearFilters()">limpar</button>' : '') +
    '<span class="scr-filter-count">' + visible + ' de ' + total +
    ' empresas' +
    (subjectOutside
      ? ' · a ★ analisada está fora dos filtros (fica visível)' : '') +
    '</span></div>';
}

window.scrFilterInput = function(input) {
  var key = input.getAttribute('data-scrf');
  if (!key) return;
  scrState.filter[key] = input.value;
  clearTimeout(_scrFilterTimer);
  // the debounce rides the TYPING, not the render — a filter that
  // re-rendered on every keystroke would eat the cursor (the card's
  // innerHTML swaps whole).
  _scrFilterTimer = setTimeout(function() {
    if (scrState.data) {
      var card = document.getElementById('scr-table-card');
      if (card) card.innerHTML = scrTableInnerHtml(scrState.data);
    }
  }, 400);
};

window.scrClearFilters = function() {
  SCR_FILTER_KEYS.forEach(function(k) { scrState.filter[k] = ''; });
  clearTimeout(_scrFilterTimer);
  if (scrState.data) {
    var card = document.getElementById('scr-table-card');
    if (card) card.innerHTML = scrTableInnerHtml(scrState.data);
  }
};

function scrTableInnerHtml(data) {
  var fr = scrFilteredRows(data);
  var rows = fr.rows;
  var best = _scrBestMap(rows);
  var total = (data.table || []).length;
  var html = '<div class="cmp-chart-head"><div class="cmp-chart-title">Empresas do Setor' +
    (data.sector ? ' — ' + esc(data.sector) : '') + '</div></div>' +
    '<p class="cmp-chart-desc">Todas as companhias do setor na Bridge (uma ' +
    'classe de ação por empresa — a mais líquida). Clique nos títulos para ' +
    'ordenar; ✓ marca o melhor valor de cada coluna. A linha destacada é a ' +
    'empresa analisada. Os filtros de faixa (P/L, Div Yield, Market Cap) ' +
    'estreitam a lista — o ✓ re-ranqueia dentro do que sobrou, e a ★ ' +
    'analisada nunca sai da tabela.</p>' +
    scrFilterBarHtml(rows.length, total, fr.subjectOutside) +
    '<div class="scr-tablewrap"><table class="scr-table"><thead><tr>' +
    _scrSortTh('ticker', 'Empresa') +
    _scrSortTh('price', 'Preço') +
    _scrSortTh('market_cap', 'Market Cap') +
    _scrSortTh('p_l', 'P/L') +
    _scrSortTh('p_vpa', 'P/VPA') +
    _scrSortTh('ev_ebitda', 'EV/EBITDA') +
    _scrSortTh('roe', 'ROE') +
    _scrSortTh('dy', 'Div Yield') +
    _scrSortTh('receita', 'Receita Líq.', 'scr-col-fin') +
    _scrSortTh('ebitda', 'EBITDA', 'scr-col-fin') +
    _scrSortTh('marg_ebitda', 'Marg. EBITDA') +
    _scrSortTh('cresc', 'Cresc. Rec.') +
    _scrSortTh('segmento', 'Segmento', 'scr-col-seg') +
    '</tr></thead><tbody>';
  rows.forEach(function(r, i) {
    var cls = r.is_subject ? ' class="scr-subject"' : '';
    var star = r.is_subject ? ' <span class="scr-star" title="empresa analisada">★</span>' : '';
    var warn = r.partial
      ? ' <span class="scr-partial" title="algumas fontes desta empresa falharam — indicadores parciais">⚠</span>'
      : '';
    html += '<tr' + cls + '>' +
      '<th scope="row"><a class="scr-tk" href="/webui/company/' +
      encodeURIComponent(r.ticker) + '">' + tkPillHtml(r.ticker) + '</a>' + star + warn +
      '<span class="scr-name" title="' + esc(r.name || '') + '">' + esc(r.name || '') + '</span></th>' +
      _scrCell(r, i, best, 'price') +
      _scrCell(r, i, best, 'market_cap') +
      _scrCell(r, i, best, 'p_l') +
      _scrCell(r, i, best, 'p_vpa') +
      _scrCell(r, i, best, 'ev_ebitda') +
      _scrCell(r, i, best, 'roe') +
      _scrCell(r, i, best, 'dy') +
      _scrCell(r, i, best, 'receita', 'scr-col-fin') +
      _scrCell(r, i, best, 'ebitda', 'scr-col-fin') +
      _scrCell(r, i, best, 'marg_ebitda') +
      _scrCell(r, i, best, 'cresc') +
      '<td class="scr-col-seg">' + esc(r.segmento || '—') + '</td>' +
      '</tr>';
  });
  html += '</tbody></table></div>';
  return html;
}

function scrTableHtml(data) {
  // The card carries its own id — scrSortBy re-renders JUST this card
  // (charts and the rest of the screen stay mounted).
  return '<div class="cmp-chartcard" id="scr-table-card">' +
    scrTableInnerHtml(data) + '</div>';
}

function scrSortBy(key) {
  if (!key || !scrState.data) return;
  if (scrState.sortKey === key) {
    scrState.sortDir = scrState.sortDir === 'asc' ? 'desc' : 'asc';
  } else {
    scrState.sortKey = key;
    // natural first direction: cheapest-first on min columns,
    // highest-first on max columns, A→Z on the text ones
    var col = _scrCol(key);
    scrState.sortDir = (col && col.dir === 'max') ? 'desc' : 'asc';
  }
  var card = document.getElementById('scr-table-card');
  if (card) card.innerHTML = scrTableInnerHtml(scrState.data);
}

// ── the position charts (server configs) ──

function scrChartsHtml(data) {
  var html = '<div class="cmp-chartgrid">';
  (data.charts || []).forEach(function(ch) {
    if (ch.id === 'vs_mediana') return;  // rendered after the verdict table
    html += '<div class="cmp-chartcard">' +
      '<div class="cmp-chart-head"><div class="cmp-chart-title">' + esc(ch.title) + '</div></div>' +
      (ch.desc ? '<p class="cmp-chart-desc">' + esc(ch.desc) + '</p>' : '') +
      '<div class="chart-container"><canvas id="scr-chart-' + esc(ch.id) + '"></canvas></div>' +
      '</div>';
  });
  html += '</div>';
  return html;
}

// ── the Meu Valor × Mediana verdict table ──

var SCR_VERDICTS = {
  cheap:     { txt: 'barata',   cls: 'good', title: 'abaixo da mediana do setor (menor é melhor)' },
  expensive: { txt: 'cara',     cls: 'bad',  title: 'acima da mediana do setor' },
  above:     { txt: 'acima',    cls: 'good', title: 'acima da mediana do setor (maior é melhor)' },
  below:     { txt: 'abaixo',   cls: 'bad',  title: 'abaixo da mediana do setor' },
  na:        { txt: '—',        cls: 'na',   title: 'sem comparação possível (valor indisponível ou mediana sem dados)' }
};

// [v1.28.1] the heat tint — how FAR from the median, in which DIRECTION
// (the "add heat map like you did with others tabs" ask; the valuation
// overview heatmap's green/amber/red language, applied RELATIVE to the
// sector median instead of absolute thresholds). [v1.28.2] applied to
// BOTH the Meu Valor cell and the vs Setor verdict cell (the user's
// review: the heat belongs on the comparison column; the Meu Valor tint
// stays):
//   |delta| < 10%  → no tint (statistically at the median)
//   10-30% / 30-75% / 75%+ → 1 / 2 / 3 (the intensity steps)
//   favorable (cheap/above) → green; unfavorable (expensive/below) → red
function scrHeatCls(r) {
  if (!r || r.delta === null || r.delta === undefined) return '';
  if (r.verdict !== 'cheap' && r.verdict !== 'expensive' &&
      r.verdict !== 'above' && r.verdict !== 'below') return '';
  var fav = r.direction === 'above' ? r.delta > 0 : r.delta < 0;
  var mag = Math.abs(r.delta);
  var lvl = mag >= 0.75 ? 3 : mag >= 0.30 ? 2 : mag >= 0.10 ? 1 : 0;
  if (!lvl) return '';
  return 'scr-heat-' + (fav ? 'pos' : 'neg') + lvl;
}

function scrVsHtml(data) {
  var html = '<div class="cmp-chartcard">' +
    '<div class="cmp-chart-head"><div class="cmp-chart-title">Meu Valor × Mediana do Setor</div>' +
    // [v1.28.4] COPIAR RESUMO — the verdict table as a markdown summary
    // in the clipboard (the whole screen in a paste-ready block).
    '<button type="button" class="cmp-range-btn scr-copy-btn" id="scr-copy-btn" ' +
    'title="Copiar a tabela de vereditos como markdown" ' +
    'onclick="scrCopySummary()">📋 copiar resumo</button></div>' +
    '<p class="cmp-chart-desc">Cada métrica da empresa contra a mediana do ' +
    'setor. Múltiplos de valuation e alavancagem: menor que a mediana = ' +
    'barata. Qualidade (ROE, ROA, margens, Div Yield, crescimento): maior ' +
    'que a mediana = acima. Múltiplos negativos são prejuízo — ficam sem ' +
    'veredito. O fundo do Meu Valor e do vs Setor marca a distância da ' +
    'mediana: verde = favorável, vermelho = desfavorável — quanto mais ' +
    'forte, mais distante.</p>' +
    '<div class="scr-tablewrap"><table class="scr-table scr-vs-table"><thead><tr>' +
    '<th>Métrica</th><th>Meu Valor</th><th>Mediana do Setor</th>' +
    '<th title="A posição da empresa no ranking do setor para esta métrica">Posição</th>' +
    '<th>Delta</th><th>vs Setor</th>' +
    '</tr></thead><tbody>';
  (data.vs_rows || []).forEach(function(r) {
    var v = SCR_VERDICTS[r.verdict] || SCR_VERDICTS.na;
    var deltaCls = (r.verdict === 'cheap' || r.verdict === 'above') ? 'good'
      : (r.verdict === 'expensive' || r.verdict === 'below') ? 'bad' : 'na';
    // [v2.0.2] The scheme chips on the Meu Valor / Mediana cells (the
    // user's "forgot to apply some of the color schemes to … screener"
    // round): r.my_chip/r.med_chip — the same {bg, color, range} shape the
    // comparison grid's cells wear (the range carries the verdict word —
    // "0,10 < X ≤ 0,20 — Saudável"); plain value when the row's metric
    // has no scheme.
    function chipCell(chip, txt) {
      if (chip && chip.bg) {
        return '<span class="dpa-chip" style="background:' + safeColor(chip.bg) +
          ';color:' + safeColor(chip.color) + '"' +
          (chip.range ? ' title="Faixa: ' + valEsc(chip.range) + '"' : '') + '>' +
          valEsc(txt) + '</span>';
      }
      return esc(txt);
    }
    html += '<tr><th scope="row" class="cmp-rowlabel" title="' + esc(r.tip || '') + '">' +
      esc(r.label) + (r.tip ? ' <span class="cmp-info" aria-hidden="true">ⓘ</span>' : '') + '</th>' +
      '<td class="scr-heat-cell ' + scrHeatCls(r) + '">' + chipCell(r.my_chip, r.my_fmt) + '</td>' +
      '<td>' + chipCell(r.med_chip, r.med_fmt) + '</td>' +
      // [v1.28.4] the Posição column — the subject's rank inside the
      // sector per metric ("P/L: 12º de 38"). 1º wears the success
      // green — the top of the sector on that metric; ties share the
      // better rank server-side (standard competition ranking).
      '<td class="scr-pos' + (r.pos_rank === 1 ? ' scr-pos-top' : '') + '"' +
      ((r.pos_rank && r.pos_of) ? ' title="' + r.pos_rank + 'º entre as ' +
        r.pos_of + ' empresas do setor com valor válido"' : '') + '>' +
      esc(r.pos_fmt || '—') + '</td>' +
      '<td class="scr-delta-' + deltaCls + '">' + esc(r.delta_fmt) + '</td>' +
      // [v1.28.2] the heat tint rides the VERDICT cell too (the user's
      // ask: the distance-to-median heat on the vs Setor column, keeping
      // the Meu Valor tint) — same bands, same colors, so the whole row
      // reads at one glance: how far (intensity) and which way (green/
      // red), with the badge spelling the verdict out.
      '<td class="scr-heat-cell ' + scrHeatCls(r) + '"><span class="scr-badge scr-badge-' + v.cls + '" title="' + esc(v.title) + '">' +
      esc(v.txt) + '</span></td></tr>';
  });
  html += '</tbody></table></div></div>';

  // the vs-median grouped bars close the page (its own card, full width).
  (data.charts || []).forEach(function(ch) {
    if (ch.id !== 'vs_mediana') return;
    html += '<div class="cmp-chartcard">' +
      '<div class="cmp-chart-head"><div class="cmp-chart-title">' + esc(ch.title) + '</div></div>' +
      (ch.desc ? '<p class="cmp-chart-desc">' + esc(ch.desc) + '</p>' : '') +
      '<div class="chart-container"><canvas id="scr-chart-' + esc(ch.id) + '"></canvas></div>' +
      '</div>';
  });
  return html;
}

// ── [v1.28.4] COPIAR RESUMO — the verdict table as markdown ──────────
// The button sits on the verdict card's head: one click, the whole
// screen (subject + sector + one markdown row per metric, values as
// the PT-BR strings the table already shows) lands in the clipboard,
// ready to paste anywhere markdown renders. The async Clipboard API
// goes first; the execCommand textarea fallback covers the older /
// non-secure contexts; the button tells which one won.
function _scrClipboardFallback(text) {
  try {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    var ok = document.execCommand('copy');
    document.body.removeChild(ta);
    return ok;
  } catch (e) {
    return false;
  }
}

function _scrClipboard(text) {
  return new Promise(function(resolve) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(
        function() { resolve(true); },
        function() { resolve(_scrClipboardFallback(text)); });
    } else {
      resolve(_scrClipboardFallback(text));
    }
  });
}

window.scrCopySummary = function() {
  var d = scrState.data;
  if (!d) return;
  var lines = [];
  lines.push('# ' + d.ticker + (d.name ? ' — ' + d.name : ''));
  if (d.sector) {
    lines.push('*Setor: ' + d.sector + ' · ' + (d.company_count || '—') +
      ' empresa' + ((d.company_count || 0) > 1 ? 's' : '') + '*' +
      (d.price !== null && d.price !== undefined
        ? ' · Preço ' + fmtBRL(d.price) : '') +
      (d.price_date ? ' (' + d.price_date + ')' : ''));
  }
  lines.push('');
  lines.push('| Métrica | Meu Valor | Mediana do Setor | Posição | Delta | Veredito |');
  lines.push('| --- | --- | --- | --- | --- | --- |');
  (d.vs_rows || []).forEach(function(r) {
    var v = SCR_VERDICTS[r.verdict] || SCR_VERDICTS.na;
    lines.push('| ' + r.label + ' | ' + (r.my_fmt || '—') + ' | ' +
      (r.med_fmt || '—') + ' | ' + (r.pos_fmt || '—') + ' | ' +
      (r.delta_fmt || '—') + ' | ' + v.txt + ' |');
  });
  lines.push('');
  lines.push('_Fonte: WebUI Screener — dados CVM (DFP/ITR) e B3 (COTAHIST)._');
  var btn = document.getElementById('scr-copy-btn');
  _scrClipboard(lines.join('\n')).then(function(ok) {
    if (!btn) return;
    btn.textContent = ok ? '✓ copiado' : '✗ não copiou';
    setTimeout(function() {
      btn.textContent = '📋 copiar resumo';
    }, 2000);
  });
};

function scrMountCharts(box, data) {
  (data.charts || []).forEach(function(ch) {
    var canvas = document.getElementById('scr-chart-' + ch.id);
    if (canvas) renderValChart(canvas, ch.cd);
  });
  scrMountHist();
}

// ── Painel (landing page) [WebUI v1.19] ─────────────────────────────
// The dashboard's own loader — NOT the generic subtab recipe: the landing
// page is a launcher, not a report. GET /api/webui/home returns the KPI row
// (rendered through the SHARED valKpisHtml — same cards as every other
// page) + 5 ranked ticker CARDS whose rows are <a> links into the company
// pages (ticker · name · value · colored variation · context extra).
// Server ships pre-formatted PT-BR strings; the client only colorizes
// (leading '+' → val-pos, '-' → val-neg — the variation contract carries
// the sign explicitly, null → '—').
//
// [v1.19 fix 1] SINGLE-FLIGHT: the old guard set _loaded only AFTER the
// fetch resolved, so the direct boot + the sync-box/banner afterSettle
// triggers all passed the check while the first request was still in
// flight (3 concurrent /api/webui/home calls per page load) — and the 30s
// sync-box refresh kept firing new ones, so a slow snapshot compounded
// forever. The guard is keyed to the PANE ELEMENT (a fresh DOM node per
// page load — the sidebar is plain <a> navigation, so every load gets a
// new kpiBox): all triggers within one page see the same node and no-op,
// a re-entered pane (future soft swap) gets a fresh request. A failed
// fetch resets it so the next trigger can retry.
var _homeReq = null;
// [v2.1.0] THE GRID PAINEL — one loader, one grid (#home-grid): every
// widget (macro · ticker · ranking · alert) arrives in one payload and
// places by the flat `painel.layout` (the server resolves the layout —
// a saved one or the legacy-lists seed — and ships it as data.layout).
window.loadHomeData = function() {
  var grid = document.getElementById('home-grid');
  if (!grid) return;
  // [v2.0.7] The shared column count rides the pane's own boot (the
  // grid renders empty first — the alignment is visible from frame one).
  syncHomeGrids();
  if (_homeReq && _homeReq.box === grid) return;   // this pane: in flight or done
  var req = { box: grid, done: false };
  _homeReq = req;
  fetch('/api/webui/home?_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(data) {
      req.done = true;
      renderHome(grid, data);
    })
    .catch(function(err) {
      if (_homeReq === req) _homeReq = null;   // allow a later trigger to retry
      var msg = '<div class="error">Erro: ' + esc(err.message) + '</div>';
      grid.innerHTML = msg;
    });
};

// [v1.28.3] The price pill — the Ações family's 22-range palette
// (server-computed {pill, text, range}; the palette lives in Python —
// skills/_colors/price.py, the acoes.py precedent — the client only
// renders). Solid band chip in the Insiders cargo/tipo pill shape:
// rounded, bold, mono, the range label in the tooltip.
function homePricePill(price, value, cls) {
  if (!price) return valEsc(value);
  return '<span class="home-price-pill' + (cls || '') + '" style="background:' +
    safeColor(price.pill) + ';color:' + safeColor(price.text) +
    '" title="Faixa de preço (Ações): ' + valEsc(price.range) + '">' +
    valEsc(value) + '</span>';
}

function homeTickerRow(item) {
  var v = item.variation;
  var vHtml;
  if (v === null || v === undefined) {
    vHtml = '<span class="muted">—</span>';
  } else {
    var cls = v.charAt(0) === '-' ? 'val-neg'
            : (v.charAt(0) === '+' ? 'val-pos' : 'val-zero');
    vHtml = '<span class="' + cls + '">' + valEsc(v) + '</span>';
  }
  // [v1.28.3] The STANDARDIZED row — "ticker - that extra info -
  // price - %" (the user's ask): the SECOND slot carries the card's
  // context (peso / negócios / volume — the label in the tooltip) and
  // falls back to the NAME for the cards with no extra (altas/baixas
  // and the BDR twins — "volume or peso or negocios or name"). The
  // PRICE is always the main value and always wears the palette pill
  // (the volumes card included — its cotação IS the main price now,
  // the volume rides the info slot).
  var valHtml = homePricePill(item.price, item.value);
  var infoHtml;
  if (item.extra) {
    infoHtml = item.extra.price
      ? homePricePill(item.extra.price, item.extra.text, ' home-price-pill-xs')
      : valEsc(item.extra.text);
  } else {
    infoHtml = '<span class="tk-name" title="' + valEsc(item.name) + '">' +
      valEsc(item.name) + '</span>';
  }
  // [v1.28.3] The extra's tooltip carries the VALUE ("the tooltip
  // should be Volume - Value") — exactly "volume — R$ 1,87 bi", no
  // company name: the info slot ellipsizes, so the tooltip is the one
  // place the whole volume reads.
  var infoTip = item.extra
    ? (valEsc(item.extra.label || '') + ' — ' + valEsc(item.extra.text || ''))
    : valEsc(item.name);
  return '<a class="ticker-row" href="/webui/company/' +
         encodeURIComponent(item.ticker) + '" title="' + infoTip + '">' +
    '<span class="tk">' + tkPillHtml(item.ticker) + '</span>' +
    '<span class="tk-info" title="' + infoTip + '">' + infoHtml + '</span>' +
    '<span class="tk-val">' + valHtml + '</span>' +
    '<span class="tk-var">' + vHtml + '</span>' +
    '</a>';
}

function homeCard(card, width, entry) {
  // [v2.0.19] GRID GROUNDWORK — data-painel-id: the GLOBALLY unique
  // identity (openai 5: the ranking `ibov` and the live macro `ibov`
  // collide on the section-local key; the flat grid layout keys on
  // this one). data-painel-key stays (the current three-list editor).
  // [v2.1.0] the card wears its BUCKET class (.painel-w-* — the
  // layout entry's `width` field; medium by default, the v2.0.x look).
  var h = '<div class="home-card painel-w-' + valEsc(width || 'medium') +
    '" data-painel-key="' +
    esc(String(card.key != null ? card.key : '')) + '" data-painel-id="ranking:' +
    esc(String(card.key != null ? card.key : '')) + '">';
  // [v2.0.18] The ⠿ grip — the Painel's direct drag-and-drop (the
  // card is the identity; the grip is the draggable element so the
  // card's own link-drag stays the browser's native "drag this URL").
  h += painelDragHandle();
  // [v2.1.3] the ◢ resize grip — the bottom-right corner's own handle.
  h += painelResizeHandle();
  // [v2.1.5 · F2] the ✕ hide button — the top-right corner's own.
  h += painelHideHandle();
  h += '<div class="home-card-head"><div class="home-card-title">' +
       valEsc(card.title) + '</div>';
  if (card.subtitle) {
    h += '<div class="home-card-sub">' + valEsc(card.subtitle) + '</div>';
  }
  h += '</div>';
  if (card.error) {
    h += '<div class="home-card-error">' + valEsc(card.error) + '</div>';
  } else if (card.items && card.items.length) {
    // [v2.1.5 · F4] THE PER-WIDGET OPTS PASSTHROUGH: a ranking entry
    // can carry opts.rows (the ⚙️ "linhas" select — 5 or 10) and the
    // card shows only that many rows (the scroll wrapper still owns
    // whatever doesn't fit); no opts = ALL rows, exactly as shipped.
    var rowsN = (entry && entry.opts) ? parseFloat(entry.opts.rows) : NaN;
    var rows = (isFinite(rowsN) && rowsN >= 1 && rowsN <= 20)
      ? card.items.slice(0, Math.floor(rowsN)) : card.items;
    // [v2.1.1] The rows live in the SCROLL wrapper — a fixed row-span
    // card shows what fits and scrolls the rest (never resizes).
    h += '<div class="home-card-scroll">' +
      rows.map(homeTickerRow).join('') + '</div>';
  } else {
    h += '<div class="muted home-card-empty">Sem dados</div>';
  }
  return h + '</div>';
}

// [v1.28.3] The ticker card's CHART — the middle band: an inline SVG
// of the 52-week close series (server-shipped, ≤40 points), stretched
// to the FULL card width (preserveAspectRatio="none" +
// vector-effect keeps the stroke uniform), a soft green fill under
// the line (the mockup's tinted chart) and a DASHED REFERENCE LINE
// marking the last close ("the chart has a line in the value instead
// of displaying the value over the chart") — the price itself lives
// in the header band's pill; the line only shows WHERE it sits on the
// series, painted with the price-band palette so pill + reference
// line + the position bar under the chart read as one scheme.
function homeSparkHtml(spark, price) {
  if (!spark || spark.length < 2) {
    // No series (unsynced window / degraded symbol) — the empty state
    // keeps the middle band's height so the card doesn't collapse.
    return '<div class="home-tk-spark is-empty" title="Série de 52 semanas indisponível">' +
      '<span class="muted">—</span></div>';
  }
  var W = 100, H = 40, PAD = 3;
  var lo = Math.min.apply(null, spark);
  var hi = Math.max.apply(null, spark);
  var span = (hi - lo) || 1;
  var n = spark.length;
  var pts = [];
  for (var i = 0; i < n; i++) {
    var x = n > 1 ? (i / (n - 1)) * W : 0;
    var y = PAD + (1 - (spark[i] - lo) / span) * (H - 2 * PAD);
    pts.push(x.toFixed(2) + ',' + y.toFixed(2));
  }
  var lastY = parseFloat(pts[n - 1].split(',')[1]);
  // The soft area under the line (down to the chart's floor).
  var area = '0,' + H + ' ' + pts.join(' ') + ' ' + W + ',' + H;
  // The value's reference line — dashed, in the band color when the
  // palette knows the price (plain neutral gray when it doesn't).
  var refStyle = price
    ? ' style="stroke:' + safeColor(price.pill) + '"'
    : '';
  return '<div class="home-tk-spark" title="Fechamentos das últimas 52 semanas — a linha tracejada marca o último fechamento">' +
    '<svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="none" ' +
      'aria-hidden="true" focusable="false">' +
      '<polygon class="home-tk-spark-area" points="' + area + '"/>' +
      '<line class="home-tk-spark-ref" x1="0" x2="' + W + '" y1="' +
        lastY.toFixed(2) + '" y2="' + lastY.toFixed(2) + '"' +
        ' vector-effect="non-scaling-stroke"' + refStyle + '/>' +
      '<polyline class="home-tk-spark-line" points="' + pts.join(' ') + '"' +
        ' vector-effect="non-scaling-stroke"/>' +
    '</svg></div>';
}

// [v2.0.18] The ⠿ grip HTML — the draggable handle every Painel card
// wears (revealed on hover; touch keeps it visible). The grip carries
// the drag; the CARD carries data-painel-key (the identity the save
// reads — grid-groundwork: the future free-grid layout keeps the same
// identity per box).
function painelDragHandle() {
  return '<span class="painel-drag" draggable="true" ' +
    'title="⠿ Arraste para reordenar no Painel" ' +
    'aria-label="Arraste para reordenar no Painel">⠿</span>';
}

// [v2.1.3] THE RESIZE GRIP — the user's ask ("as we can grab top right
// corner to move widget, i want to ass so right botton corver we
// rezise the widget"): the ⠿ grip up top MOVES the card; this ◢ grip
// on the BOTTOM-RIGHT corner RESIZES it — the pointer drags the card's
// width (columns) and height (row units) live, the drop commits the
// same painel.layout the drag writes. Pointer events, not HTML5 DnD
// (resize needs the pointer's continuous position, not a cell drop).
function painelResizeHandle() {
  return '<span class="painel-resize" ' +
    'title="◢ Arraste para redimensionar o widget" ' +
    'aria-label="Redimensionar o widget">◢</span>';
}

// [v2.1.5 · F2] THE ✕ HIDE BUTTON HTML — the card's TOP-RIGHT corner
// (the ⠿ grip moved to the top-LEFT, the user's ask: "i want to move
// the icon to move widget from right to left side, and add an X on
// right top side to [hide]"): removes the widget from the Painel —
// the id leaves painel.layout + the legacy slices (the ⚙️ Gerenciar
// Painel's 🗑️ own action, right on the card). The click guard in
// initPainelDrag keeps it from ever opening the card's link.
function painelHideHandle() {
  return '<span class="painel-hide" ' +
    'title="Ocultar widget — volta pelo ⚙️ Gerenciar Painel" ' +
    'aria-label="Ocultar widget">✕</span>';
}

function homeTickerCard(tc, width) {
  // [v1.28.3] The ticker KPI card reads in THREE HORIZONTAL BANDS
  // (the user's mockup, top → bottom): the HEADER — ticker + badge +
  // name on the left, the price PILL and the day % right-aligned;
  // the CHART — the green 52-week line across the FULL card width
  // with the value's dashed reference line, the 52-week POSITION bar
  // under it ("keep that progression bar under the chart with posição
  // do range de 52 semanas"); the STATS — Mín 52 sem (first), Máx 52
  // sem, Volume (dia), label left / value right. ANY share-like
  // instrument (home.ticker_kpis: ações, FIIs, ETFs, BDRs). The whole
  // card links to the company page — the landing page is a launcher.
  // [v2.1.0] the card wears its BUCKET class (.painel-w-* — the
  // layout entry's `width`; medium by default) — the old
  // grid-column: span 2 lives in the bucket now.
  var v = tc.variation;
  var cls = v === null || v === undefined ? 'val-zero'
    : (v.charAt(0) === '-' ? 'val-neg' : (v.charAt(0) === '+' ? 'val-pos' : 'val-zero'));
  var priceHtml = tc.price
    ? homePricePill(tc.price, tc.value, ' home-price-pill-lg')
    : '<span class="home-tk-price">' + valEsc(tc.value) + '</span>';
  // The 52-week position bar — fill width = pos_52%, the fill painted
  // with the price band color (the scheme reads as one: pill + line +
  // bar).
  var barHtml = '';
  if (tc.pos_52 !== null && tc.pos_52 !== undefined && tc.price) {
    barHtml = '<div class="home-tk-bar" title="Posição no range de 52 semanas: ' +
      tc.pos_52 + '%">' +
      '<div class="home-tk-bar-fill" style="width:' + Math.max(2, Math.min(100, tc.pos_52)) +
      '%;background:' + safeColor(tc.price.pill) + '"></div></div>';
  } else {
    barHtml = '<div class="home-tk-bar is-empty" title="Range de 52 semanas indisponível">' +
      '</div>';
  }
  // [v2.0.19] GRID GROUNDWORK — data-painel-id (the globally unique
  // identity the flat grid layout keys on; the local key stays).
  // [v2.1.0] the bucket class (the layout entry's `width`).
  return '<a class="home-card home-tk-card painel-w-' +
    valEsc(width || 'medium') +
    '" data-painel-key="' +
    esc(tc.ticker) + '" data-painel-id="ticker:' + esc(tc.ticker) +
    '" href="/webui/company/' +
    encodeURIComponent(tc.ticker) + '" title="' + valEsc(tc.tooltip || '') + '">' +
    painelDragHandle() +
    painelResizeHandle() +
    painelHideHandle() +
    '<div class="home-tk-stack">' +
      '<div class="home-tk-head">' +
        '<div class="home-tk-head-id">' +
          '<div class="home-tk-tkline">' + tkPillHtml(tc.ticker) +
            (tc.kind ? '<span class="home-tk-kind">' + valEsc(tc.kind) + '</span>' : '') +
          '</div>' +
          (tc.name ? '<div class="home-tk-name" title="' + valEsc(tc.name) + '">' +
            valEsc(tc.name) + '</div>' : '<div class="home-tk-name">&nbsp;</div>') +
        '</div>' +
        '<div class="home-tk-head-quote">' +
          '<div class="home-tk-quote">' + priceHtml + '</div>' +
          '<div class="home-tk-var ' + cls + '">' +
            (v === null || v === undefined ? '—' : valEsc(v)) + '</div>' +
        '</div>' +
      '</div>' +
      '<div class="home-tk-chart">' +
        homeSparkHtml(tc.spark, tc.price) +
        barHtml +
      '</div>' +
      '<div class="home-tk-meta">' +
        // [v2.0.20] The bottom band reads as a 2×2 GRID (the user's
        // ask — "i want it to have 2 columns"), label left / value
        // right inside each cell, columns = [min/max 52 | volume/
        // negócios]: the reorganization frees the vertical space the
        // 52-week position bar above needs (the "from 3 rows" gain
        // the user called out).
        '<div class="home-tk-meta-row"><span>Mín 52 sem</span>' +
          '<span class="home-tk-rval">' +
          (tc.low_52 ? valEsc(tc.low_52) : '—') + '</span></div>' +
        '<div class="home-tk-meta-row"><span>Volume (dia)</span>' +
          '<span class="home-tk-rval">' +
          (tc.volume ? valEsc(tc.volume) : '—') + '</span></div>' +
        '<div class="home-tk-meta-row"><span>Máx 52 sem</span>' +
          '<span class="home-tk-rval">' +
          (tc.high_52 ? valEsc(tc.high_52) : '—') + '</span></div>' +
        // [v2.0.20] Negócios (dia) — the day's trade count (the
        // user's ask: the 2×2's fourth cell).
        '<div class="home-tk-meta-row"><span>Negócios (dia)</span>' +
          '<span class="home-tk-rval">' +
          (tc.trades ? valEsc(tc.trades) : '—') + '</span></div>' +
      '</div>' +
    '</div></a>';
}

// [v2.1.0] THE GRID'S MACRO CARD — a BARE .kpi-card (valKpisHtml wraps
// its own .kpi-grid; the grid places the cards directly). The payload's
// kpis arrive with `key` (the section-local identity) + the card HTML is
// the same valKpisHtml cell (label + value + the delta chip + the ⓘ
// tooltip), plus the ⠿ grip and BOTH identities the drag reads.
function homeMacroCard(k, width) {
  var tip = k.tooltip || '';
  var h = '<div class="kpi-card painel-w-' + valEsc(width || 'small') + '"' +
    ' data-painel-key="' + esc(String(k.key != null ? k.key : '')) + '"' +
    ' data-painel-id="macro:' + esc(String(k.key != null ? k.key : '')) + '"' +
    (tip ? ' title="' + valEsc(tip) + '"' : '') + '>' +
    painelDragHandle() +
    painelResizeHandle() +
    painelHideHandle() +
    '<div class="kpi-label">' + valEsc(k.label) +
    (tip ? ' <span class="val-info">ⓘ</span>' : '') + '</div>' +
    '<div class="kpi-value">' + valChipHtml(k.chip, k.value) +
    (k.delta && k.delta.text
      ? ' <span class="kpi-delta ' +
        (k.delta.dir === 1 ? 'val-pos'
          : (k.delta.dir === -1 ? 'val-neg' : 'val-zero')) + '" ' +
        'title="vs mês anterior">' + valEsc(String(k.delta.text)) + '</span>'
      : '') +
    '</div></div>';
  return h;
}

// [v2.1.0] THE GRID'S ALERT CARD — mistral's ⚠️ DARF card (the fourth
// widget family): the ranking card's own shape, one compact line per
// open DARF (flag · código · valor · vencimento · usuário), the whole
// card linking into the Carteira (the 🧾 IR box lives at the user
// level). The muted empty state keeps it a quiet citizen.
// [v2.1.4] THE TABBED ALERT CARD — the two 📅 cards (próximos
// proventos / próximas demonstrações) ship TWO tabbed lists (Minha
// carteira — only what the book currently OWNS — and Todos), the tab
// state riding the module-scoped _alertTabState map (a re-render keeps
// the choice; the switch re-renders just the card's own body). The
// rows read TICKER · TIPO | value | date — the DPA + data com pair on
// the proventos card, the countdown + até pair on the demonstrações —
// single compact lines that FIT the box (the v2.1.3 rows wrapped and
// scrolled; the compact grid + the taller 3-unit seed own the fit now).
var _alertTabState = {};   // card key → active tab key

function homeAlertBodyHtml(card, list) {
  if (card.error) {
    return '<div class="home-card-error">' + valEsc(card.error) + '</div>';
  }
  // [v2.1.10] THE 🔥 HEATMAP BODY (roadmap — the Painel's grid-native
  // year × month card): the same heat grid the 🪙 Proventos tab wears,
  // rendered from the card's own {years, cells, max, months} payload —
  // the intensity walks 0 → max over the brand's own dim ramp, empty
  // months stay muted.
  if (list && list.heatmap && list.heatmap.years
      && list.heatmap.years.length) {
    var hm = list.heatmap;
    var hmax = parseFloat(hm.max) || 0;
    var months = hm.months || ['jan', 'fev', 'mar', 'abr', 'mai', 'jun',
                               'jul', 'ago', 'set', 'out', 'nov', 'dez'];
    var hh = '<div class="home-card-scroll"><div class="home-heat">' +
      '<table class="home-heat-table"><thead><tr><th></th>' +
      months.map(function(m) { return '<th>' + valEsc(m) + '</th>'; }).join('') +
      '</tr></thead><tbody>';
    hm.years.forEach(function(y) {
      var row = (hm.cells && hm.cells[y]) || [];
      hh += '<tr><td class="home-heat-year">' + valEsc(String(y)) + '</td>';
      for (var mi = 0; mi < 12; mi++) {
        var v = row[mi];
        if (v === null || v === undefined) {
          hh += '<td class="home-heat-cell is-empty">·</td>';
          continue;
        }
        var t = hmax > 0 ? Math.max(0.06, v / hmax) : 0.06;
        var vBr = String(Math.round(v * 100) / 100).replace('.', ',');
        hh += '<td class="home-heat-cell" style="background:' +
          'color-mix(in srgb, var(--color-accent, #0d9488) ' +
          Math.round(10 + t * 62) + '%, transparent)"' +
          ' title="' + valEsc(months[mi] + '/' + String(y) + ': R$ ' + vBr) +
          '">' + (v >= 0.005 ? vBr : '0') + '</td>';
      }
      hh += '</tr>';
    });
    hh += '</tbody></table></div></div>';
    if (list.note) {
      hh += '<div class="home-card-sub home-alert-extra">' +
        valEsc(list.note) + '</div>';
    }
    return hh;
  }
  var items = (list && list.items) || [];
  if (items.length) {
    var h = '<div class="home-card-scroll">' + items.map(function(it) {
      // [v2.1.4] the date reads AS SHIPPED (each card's rows carry
      // their own "com dd/mm" / "em Nd" / "próx. dd/mm" strings).
      // [v2.1.8] the DARF-only "vence " prefix and the ✓ pago button
      // left with the card that carried them (this round's removal —
      // the IR table's own toggle keeps managing the months).
      // [v2.1.10] THE PROVENTOS ROW SPLIT (the user's widgets.png):
      // rows carrying {ticker, type_key} render TICKER + the SAME
      // pastel prov-badge the company Proventos tab and the DVA
      // family wear (one color vocabulary) — no per-row 💰, no
      // "TK · TIPO" composite; the date keeps its own slot.
      // [v2.1.11] THE SCHEMES ARRIVE (the user's ask: "apply company
      // color scheme and DPA to company names and proventos"): the
      // ticker wears the tkPill (the ending's hue — the same pill
      // every table in the app wears) and the value wears the DPA
      // chip (the payload's own {bg, color, range} from
      // skills/_colors/dpa.py — the salmon → blues range ranking).
      if (it.ticker) {
        var tkey = String(it.type_key || 'outros');
        var tkCss = 'prov-badge prov-badge-' +
          valEsc(tkey === 'atm' ? 'at_monetaria' : tkey);
        var valCell = valEsc(it.value_br || '—');
        if (it.dpa && it.dpa.bg) {
          valCell = '<span class="dpa-chip alert-dpa-chip" style="background:' +
            safeColor(it.dpa.bg) + ';color:' + safeColor(it.dpa.color) +
            '" title="Faixa de valor (DPA): ' + valEsc(it.dpa.range || '') +
            '">' + valCell + '</span>';
        }
        return '<div class="home-alert-row">' +
          '<a class="home-alert-item" href="' +
          (card.href || '/webui/carteira') + '" title="' +
          valEsc(it.ticker + ' · ' + (it.value_br || '') +
                 (it.due_br ? ' · ' + it.due_br : '')) + '">' +
          '<span class="alert-tk">' + tkPillHtml(it.ticker) + '</span>' +
          '<span class="alert-type"><span class="' + tkCss + '">' +
          valEsc(it.type_label || '') + '</span></span>' +
          '<span class="alert-val">' + valCell + '</span>' +
          '<span class="alert-due">' + valEsc(it.due_br || '—') + '</span>' +
          '</a>' +
          '</div>';
      }
      var due = valEsc(it.due_br || '—') +
        (it.show_user ? ' · ' + valEsc(it.user || '') : '');
      // [v2.1.10] SIGNED values color their sign (the 💼 resumo card's
      // +/− results read green/red like every other signed read).
      var vb = valEsc(it.value_br || '—');
      if (it.signed && it.value_br) {
        vb = '<span class="' + (String(it.value_br).charAt(0) === '+'
          ? 'val-pos' : (String(it.value_br).charAt(0) === '−'
          ? 'val-neg' : 'val-zero')) + '">' + vb + '</span>';
      }
      // [v2.1.13] the cash agenda's own cell — the projected balance
      // AFTER the event lands (the walk's running read).
      var bal = it.bal_br
        ? '<span class="alert-bal" title="Saldo projetado depois deste evento">' +
          valEsc(it.bal_br) + '</span>' : '';
      return '<div class="home-alert-row">' +
        '<a class="home-alert-item" href="' +
        (card.href || '/webui/carteira') + '" title="' +
        valEsc((it.code || '') + ' · ' + (it.value_br || '') +
               (it.due_br ? ' · ' + it.due_br : '') +
               (it.bal_br ? ' · saldo ' + it.bal_br : '')) + '">' +
        '<span>' + (it.flag || '') + '</span>' +
        '<span class="alert-code">' + valEsc(it.code || '') + '</span>' +
        '<span class="alert-val">' + vb + '</span>' +
        '<span class="alert-due">' + due + '</span>' +
        bal +
        '</a>' +
        '</div>';
    }).join('') + '</div>';
    if (list && list.extra_br) {
      h += '<div class="home-card-sub home-alert-extra">' +
        valEsc(list.extra_br) + '</div>';
    }
    return h;
  }
  return '<div class="home-alert-empty">' +
    valEsc((list && list.empty) || card.empty || '—') + '</div>';
}

function homeAlertCard(card, width) {
  var tabs = (card.tabs && card.tabs.length) ? card.tabs : null;
  var active = null;
  if (tabs) {
    var pref = _alertTabState[card.key];
    for (var i = 0; i < tabs.length; i++) {
      if (tabs[i].key === pref) active = tabs[i];
    }
    if (!active) active = tabs[0];
  }
  var list = active || card;
  var h = '<div class="home-card' + (tabs ? ' home-alert-tabbed' : '') +
    (card.port_kind ? ' home-alert-port' : '') +
    ' painel-w-' + valEsc(width || 'medium') +
    '" data-painel-key="' + esc(String(card.key != null ? card.key : '')) +
    '" data-painel-id="alert:' + esc(String(card.key != null ? card.key : '')) +
    '"' + (card.tooltip ? ' title="' + valEsc(card.tooltip) + '"' : '') + '>' +
    painelDragHandle() +
    painelResizeHandle() +
    painelHideHandle() +
    '<div class="home-card-head"><div class="home-card-title">' +
    valEsc(card.title || '') + '</div>';
  if (card.subtitle) {
    h += '<div class="home-card-sub">' + valEsc(card.subtitle) + '</div>';
  }
  h += '</div>';
  if (tabs) {
    h += '<div class="home-alert-tabs" role="tablist">' + tabs.map(function(t) {
      return '<button type="button" class="home-alert-tab' +
        (t === active ? ' is-active' : '') +
        '" data-alert-tab="' + esc(String(card.key)) + '|' + esc(String(t.key)) +
        '" role="tab" aria-selected="' + (t === active) + '" ' +
        'title="' + valEsc(t.label) + '">' + valEsc(t.label) + '</button>';
    }).join('') + '</div>';
  }
  h += '<div class="home-alert-body">' + homeAlertBodyHtml(card, list) + '</div>';
  return h + '</div>';
}

// [v2.1.0] THE GRID PAINEL — one renderer, one grid. The payload carries
// the resolved flat `layout` + the widget data lists (kpis / ticker_cards
// / cards / alert_cards); the renderer keys every widget by its GLOBAL
// data-painel-id, builds each card with its bucket class, and applies the
// saved grid-row/grid-column positions (re-packing when the saved
// coordinates overflow the live column count — the coordinates are
// desktop-only, the ORDER is the truth everywhere else: the mobile
// breakpoint collapses to it via CSS).
function renderHome(grid, data) {
  if (data._error) {
    grid.innerHTML = '<div class="error">' + esc(data._error) + '</div>';
    return;
  }
  // [v1.28.3] The payload stays on the window — the ⚙️ Gerenciar Painel
  // box reads card_catalog + kpi_catalog from it (no second fetch when
  // it's warm).
  window._homeData = data;
  var byId = {};
  (data.kpis || []).forEach(function(k) {
    byId['macro:' + k.key] = { w: 'macro', d: k };
  });
  (data.ticker_cards || []).forEach(function(t) {
    byId['ticker:' + t.ticker] = { w: 'ticker', d: t };
  });
  (data.cards || []).forEach(function(c) {
    byId['ranking:' + c.key] = { w: 'ranking', d: c };
  });
  (data.alert_cards || []).forEach(function(c) {
    byId['alert:' + c.key] = { w: 'alert', d: c };
  });
  var layout = (data.layout || []).filter(function(e) {
    return e && byId[e.id];
  });
  data.layout = layout;              // the ⚙️ box reads the resolved set
  var html = '';
  // [v2.1.1] The notes ride in their OWN #home-notes SIBLING above the
  // grid (minimax 3 — the v2.1.0 note lines were grid CHILDREN with no
  // grid-row, so CSS Grid's auto-placement pushed them UNDER every
  // placed cell: the "sources are down" warning landed at the very
  // bottom of the page, invisible exactly when it mattered — and an
  // EMPTY notes child would become a phantom grid item floating in a
  // gap). The template carries the div; the renderer fills it.
  // [v2.1.13] THE WHAT-CHANGED DIGEST — the top-of-page box ("what
  // happened while I was away"): one row per group (proventos
  // anunciados · pagamentos na janela · eventos corporativos · os
  // maiores do dia), each with its flag, title and compact items.
  // Hidden when no group has anything to say (the first visit says so
  // itself — the next one reads against this one's stamp).
  (function renderDigest() {
    var box = document.getElementById('home-digest');
    if (!box) return;
    var d = data.digest;
    if (!d || !d.groups || !d.groups.length) {
      box.hidden = true; box.innerHTML = '';
      return;
    }
    var since = d.since && d.since.length >= 10
      ? ' · desde ' + valEsc(d.since.slice(8, 10) + '/' + d.since.slice(5, 7) + '/' + d.since.slice(0, 4))
      : (d.first ? ' · primeira visita' : '');
    var h = '<div class="home-digest-head"><span class="home-digest-title">' +
      '🕰️ O que mudou' + since + '</span></div><div class="home-digest-body">';
    d.groups.forEach(function(g) {
      h += '<div class="home-digest-group">' +
        '<span class="home-digest-group-flag">' + valEsc(g.flag || '') + '</span>' +
        '<span class="home-digest-group-title">' + valEsc(g.title || '') +
        (g.note ? ' <span class="home-digest-group-note">— ' + valEsc(g.note) + '</span>' : '') +
        '</span><span class="home-digest-items">' +
        (g.items || []).map(function(it) {
          if (it.more) return '<span class="home-digest-more">+' + valEsc(String(it.more)) + '</span>';
          return '<span class="home-digest-item">' +
            '<b>' + valEsc(it.code || '') + '</b>' +
            (it.value_br ? ' ' + valEsc(it.value_br) : '') +
            (it.due_br ? ' <span class="muted">' + valEsc(it.due_br) + '</span>' : '') +
            '</span>';
        }).join('') + '</span></div>';
    });
    h += '</div>';
    box.hidden = false;
    box.innerHTML = h;
  })();

  var notes = '';
  if (data.kpis_note) {
    notes += '<div class="home-note home-note-line">' + valEsc(data.kpis_note) + '</div>';
  }
  if (data.kpis_live_note) {
    notes += '<div class="home-note home-note-line">🛰️ ' + valEsc(data.kpis_live_note) + '</div>';
  }
  var notesEl = document.getElementById('home-notes');
  if (notesEl) notesEl.innerHTML = notes;
  layout.forEach(function(e) {
    var m = byId[e.id];
    if (m.w === 'macro') html += homeMacroCard(m.d, e.width);
    else if (m.w === 'ticker') html += homeTickerCard(m.d, e.width);
    // [v2.1.5 · F4] the ENTRY rides the ranking call (its opts.rows
    // slices the list — see homeCard).
    else if (m.w === 'ranking') html += homeCard(m.d, e.width, e);
    else if (m.w === 'alert') html += homeAlertCard(m.d, e.width);
  });
  grid.innerHTML = html || '<div class="muted home-card-empty">Nenhum widget — gerencie pelo ⚙️.</div>';
  applyPainelLayout();
  syncHomeGrids();
}

// ═══ [v2.0.7] THE SHARED KPI COLUMN SYSTEM ═════════════════════════════
// The user's clarified Painel rule (the v2.0.6 take was WRONG — it made
// the macro cards the SAME size as the ticker cards): "I didn't say to
// make them match — extend it so 2 📈 KPIs macro would fit the same
// space as 1 📊 KPIs de tickers". The CSS answers with ONE column count
// both grids share (.home-kpis .kpi-grid + .home-tk-grid, the ticker
// card spanning 2): 2 macro cells + 1 gap = exactly 1 ticker cell. The
// count itself must FOLLOW THE WIDTH the old ticker minmax(300px, 1fr)
// chose, so the ticker cards keep their ~300px+ floor at every size:
// K = how many 300px ticker cards fit in a row → --home-cols = 2K (8 on
// a 1600px screen: 180px macro cards, 376px ticker cards; 2 on a phone
// via the ≤520px media rule). Set on .page-dashboard so both grids read
// one number; the ResizeObserver re-syncs on every container change
// (the grids render empty first, so this runs BEFORE any data lands).
function syncHomeGrids() {
  var page = document.querySelector('.page-dashboard');
  var grid = document.getElementById('home-grid');
  if (!page || !grid) return;
  var W = grid.getBoundingClientRect().width;
  if (!W) return;
  var g = parseFloat(getComputedStyle(grid).columnGap) || 16;
  var K = Math.max(1, Math.floor((W + g) / (300 + g)));
  var cols = Math.min(Math.max(2, 2 * K), 16);
  page.style.setProperty('--home-cols', String(cols));
}

// [v2.1.0] The live column count (syncHomeGrids' own math, readable by
// the packer and the ⚙️ box — 8 as the no-DOM fallback, the CSS var's
// own default).
function homeGridCols() {
  var page = document.querySelector('.page-dashboard');
  var n = 8;
  if (page) {
    var raw = parseInt(
      getComputedStyle(page).getPropertyValue('--home-cols'), 10);
    if (isFinite(raw) && raw >= 2) n = raw;
  }
  return n;
}

// ═══ [v2.1.0] THE GRID PAINEL — the placement system ═════════════════
// The v2.0.18/v2.0.20 sibling-derived HEIGHT math (the three retired
// --home-* height vars) RETIRES with the grid: the size buckets
// own the width (small = 1 col · medium = 2 · large = 3 · full = the
// row) and [v2.1.1] the HEIGHT buckets own the row span (1–8 row
// units — the fixed 92px grid rows; the family defaults carry the
// user's ratio chain: macro = 1 unit so 3 📈 stack beside 1 📊 ticker
// · ticker = 3 · ranking = 6 so 2 📊 tickers stack beside 1 🃏 ·
// alert = 3). A card's height is EXACTLY its bucket × the unit — it
// NEVER auto-resizes when a neighbor moves; the content scrolls inside
// instead.
// [v2.1.1] THE PACKER IS 2D + PLACEMENT-AWARE: the v2.1.0 row-major
// cursor could not stack widgets BESIDE taller ones — the whole point
// of the ratio chain. The OCCUPANCY model below (pass 2) is the ONE
// flow algorithm the server's seed mirrors line-for-line
// (packPainelLayout(entries, cols) with no keepPositions ≡ home.py's
// _pack_layout). Pass 1 (keepPositions) honors each entry's SAVED
// row/col when it is collision-free at the live column count — the
// drag writes positions directly (pointer → cell), so a hand-built
// arrangement SURVIVES every reload and reflow; positions that don't
// fit (a narrower window, a resized widget) fall to the first-fit and
// the layout degrades gracefully to the reading-order flow.
function painelHeightFor(e) {
  // [v2.1.1 · the ratio rework] the entry's height in HUMAN units
  // (1 linha = 92px, 0,5 steps) — the family defaults carry the
  // user's ratio sheet: macro 1 · ticker 3 · ranking 4,5 · alert 2
  // (the ranking's "extra space for top 10" is gone — 1 🃏 = 1,5 📊).
  var dflt = (e && e.section === 'macro') ? 1 :
    (e && e.section === 'ranking') ? 4.5 :
    (e && e.section === 'alert') ? 2 : 3;
  var h = e ? parseFloat(e.height) : NaN;
  return (isFinite(h) && h >= 1 && h <= 9) ? Math.round(h * 2) / 2 : dflt;
}

// [v2.1.1 · the ratio rework] the TRACK count a height spans — the
// grid rows are the 38px HALF-UNIT tracks (2 tracks + 1 gap = exactly
// the old 92px row), so a 4,5-unit ranking card owns 9 tracks (470px,
// the header + the 10 normalized ranking rows — no dead strip).
function painelTracks(e) {
  return Math.max(1, Math.round(painelHeightFor(e) * 2));
}

function painelSpanFor(e, cols) {
  // [v2.1.3] A NUMERIC width is a FREE COLUMN COUNT (1..cols — the
  // resize grip writes it; the server's _width_span mirrors this):
  // the buckets stay the ⚙️ language, the number is the grip's own.
  if (e.width === 'full') return cols;
  if (typeof e.width === 'number' && isFinite(e.width)) {
    return Math.max(1, Math.min(Math.round(e.width), cols));
  }
  return e.width === 'small' ? 1 : (e.width === 'large' ? 3 : 2);
}

function packPainelLayout(entries, cols, keepPositions) {
  // [v2.1.2] openai 1.5 — NO INPUT MUTATION (the Python _pack_layout's
  // own contract, mirrored): the entries are cloned at the boundary, so
  // a caller that passes its live layout (a preview, a what-if) never
  // has its coordinates/flags written by the packer. The two current
  // callers already protected themselves (applyPainelLayout clones;
  // syncLayoutFromLists builds fresh entries) — the helper itself now
  // owns the contract.
  entries = (entries || []).map(function(e) {
    return Object.assign({}, e);
  });
  cols = Math.max(2, parseInt(cols, 10) || 8);
  var occ = {};                       // row -> {col: true}
  function free(row, col, span, rspan) {
    for (var rr = row; rr < row + rspan; rr++) {
      var taken = occ[rr] || {};
      for (var cc = col; cc < col + span; cc++) {
        if (taken[cc]) return false;
      }
    }
    return true;
  }
  function occupy(e) {
    var span = painelSpanFor(e, cols);
    var rspan = painelTracks(e);
    for (var rr = e.row; rr < e.row + rspan; rr++) {
      occ[rr] = occ[rr] || {};
      for (var cc = e.col; cc < e.col + span; cc++) occ[rr][cc] = true;
    }
  }
  // Pass 1 — keepPositions only: the entries whose SAVED position is
  // positive, fits the live columns and is collision-free keep it (in
  // flat order; a conflict loses to the earlier entry).
  if (keepPositions) {
    entries.forEach(function(e) {
      var span = painelSpanFor(e, cols);
      var rspan = painelTracks(e);
      var row = parseInt(e.row, 10), col = parseInt(e.col, 10);
      if (isFinite(row) && isFinite(col) && row >= 1 && col >= 1 &&
          col + span - 1 <= cols && free(row, col, span, rspan)) {
        e.row = row; e.col = col;
        occupy(e);
        e._kept = true;
      } else {
        e._kept = false;
      }
    });
  }
  // Pass 2 — the pure first-fit flow (the server's own algorithm; also
  // the seed's and the ⚙️ box's placement): row-major scan for the
  // first free footprint; `full` owns the first all-free row.
  entries.forEach(function(e) {
    if (keepPositions && e._kept) { delete e._kept; return; }
    if (keepPositions) { e.row = 0; e.col = 0; }
    var span = painelSpanFor(e, cols);
    var rspan = painelTracks(e);
    if (span >= cols) {               // full — the first all-free row
      // [v2.1.5 · B1] the old `while (occ[frow])` checked only the
      // FIRST row of the footprint: a TALL full-width widget (rspan > 1)
      // whose first row was free could be placed straight OVER a
      // preserved widget rows below (occupy() then marked the same
      // cells for both — the overlap survived the pack). The WHOLE
      // footprint must be free, exactly like the column-scan branch
      // below (free() itself walks every row it covers).
      var frow = 1;
      while (!free(frow, 1, cols, rspan)) frow += 1;
      e.row = frow; e.col = 1;
    } else {
      var row = 1, col = 1;
      for (;;) {
        if (col + span - 1 > cols) { row += 1; col = 1; }
        if (free(row, col, span, rspan)) break;
        col += 1;
      }
      e.row = row; e.col = col;
    }
    occupy(e);
  });
  return entries;
}

// The first free cell AT OR AFTER a target (row, col) — the placement
// resolution the eviction flow reuses: a spot lands exactly where you
// release it when that spot is free, or at the NEXT free spot to the
// right/below (row-major from the target) when it is not. Predictable,
// physical.
function painelFirstFreeFrom(others, cols, span, rspan, target) {
  var occ = {};
  others.forEach(function(e) {
    var s = painelSpanFor(e, cols), rs = painelTracks(e);
    for (var rr = (e.row || 1); rr < (e.row || 1) + rs; rr++) {
      occ[rr] = occ[rr] || {};
      for (var cc = (e.col || 1); cc < (e.col || 1) + s; cc++) occ[rr][cc] = true;
    }
  });
  function free(row, col) {
    for (var rr = row; rr < row + rspan; rr++) {
      var taken = occ[rr] || {};
      for (var cc = col; cc < col + span; cc++) {
        if (taken[cc]) return false;
      }
    }
    return true;
  }
  var row = Math.max(1, target.row), col = Math.max(1, target.col);
  for (;;) {
    if (col + span - 1 > cols) { row += 1; col = 1; }
    if (free(row, col)) return { row: row, col: col };
    col += 1;
  }
}

// [v2.1.2] THE EVICT-AND-PLACE DROP — the user's report ("its hard to
// move around, specially the bigger widgets"): the v2.1.1 flow placed
// the dragged card at the FIRST FREE footprint at/after the pointer,
// and a big footprint (the 4,5-row ranking card) is rarely free — the
// card flew far from the pointer, the live preview jumped, and the
// drop landed somewhere you never pointed at. The drop now lands the
// card AT the pointer's cell (the footprint clamped to the live
// columns — a 3-wide card pointed at the right edge reads flush
// right): the widgets its footprint COVERS get EVICTED — each to the
// first free spot at/after its OWN position (row-major reading order,
// deterministic) — and everything else stays exactly where it is.
// Physical: you put the card where you point, the covered ones make
// room. The drop below the occupied band still appends (row clamp —
// no victims there).
function painelPlaceAt(layout, me, target, cols) {
  var span = painelSpanFor(me, cols);
  var rspan = painelTracks(me);
  var col = Math.max(1, Math.min(target.col, cols - span + 1));
  if (span >= cols) col = 1;            // full-width owns the whole row
  var row = Math.max(1, target.row);
  // the victims — every other widget whose footprint intersects mine
  var victims = [];
  (layout || []).forEach(function(x) {
    if (!x || x === me || x.id === me.id) return;
    var s = painelSpanFor(x, cols), rs = painelTracks(x);
    var xr = x.row || 1, xc = x.col || 1;
    if (xr < row + rspan && xr + rs > row &&
        xc < col + span && xc + s > col) victims.push(x);
  });
  me.row = row; me.col = col;
  // evict in reading order — each victim flows to the first free spot
  // from its own position; the dragged card and the earlier victims
  // already count as placed.
  victims.sort(function(a, b) {
    return (a.row || 1) - (b.row || 1) ||
      (a.col || 1) - (b.col || 1) ||
      (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  });
  victims.forEach(function(v) {
    var s = painelSpanFor(v, cols), rs = painelTracks(v);
    var others = (layout || []).filter(function(x) { return x !== v; });
    var spot = painelFirstFreeFrom(others, cols, s, rs,
                                   { row: v.row || 1, col: v.col || 1 });
    v.row = spot.row; v.col = spot.col;
  });
  return layout;
}

// Apply the layout to the rendered cards (grid-row / grid-column inline
// styles — the mobile breakpoint overrides them via !important, the
// coordinates stay desktop-only). [v2.1.1] The SAVED positions are the
// truth when they fit (the drag's hand-built arrangement survives
// reloads and resize round-trips); whatever doesn't fit at the LIVE
// column count flows by the reading order (minimax 6 + claude 2 — the
// v2.1.0 re-pack-only-on-overflow kept a layout saved on a narrow
// window narrow on every wider screen). The resolved set rides
// window._pnlApplied (the drag's occupancy reads it — the live
// entries keep their saved values untouched).
function applyPainelLayout() {
  var grid = document.getElementById('home-grid');
  if (!grid || !window._homeData || !window._homeData.layout) return;
  var cols = homeGridCols();
  var work = window._homeData.layout.map(function(x) {
    var c = {};
    for (var k in x) c[k] = x[k];
    return c;
  });
  // [v2.1.2] openai 1.5's own catch: the packer NO LONGER mutates its
  // input (it clones at the boundary and returns the packed copies) —
  // the RESOLVED layout is the RETURN VALUE (the v2.1.1 code read
  // `work` back and every card collapsed to (1,1) the moment the
  // no-mutation contract landed; the browser E2E caught it).
  window._pnlApplied = packPainelLayout(work, cols, true);
  var nodes = grid.querySelectorAll('[data-painel-id]');
  var byId = {};
  for (var i = 0; i < nodes.length; i++) {
    byId[nodes[i].getAttribute('data-painel-id')] = nodes[i];
  }
  // the RESOLVED set drives the styles (the return value — never the
  // unplaced `work` twin; the E2E-caught regression's second half).
  window._pnlApplied.forEach(function(e) {
    var el = byId[e.id];
    if (!el) return;
    var span = painelSpanFor(e, cols);
    var rspan = painelTracks(e);
    el.style.gridRow = (e.row || 1) + ' / span ' + rspan;
    el.style.gridColumn = (e.col || 1) + ' / span ' + span;
  });
}

// ═══ [v2.1.0] THE GRID PAINEL'S DIRECT DRAG-AND-DROP — CROSS-SECTION ═════
// The v2.0.18 same-section reorder grew up: every Painel card (macro ·
// ticker · ranking · alert) drags ANYWHERE on the ONE grid — the
// user's ask: "reorganize all the boxes in a grid, where we will be
// able to move boxes around and organize them on the grid".
// [v2.1.1] THE DRAG IS A PLACEMENT (the user's ask this round: "my goal
// with those widgets and grid is to freely organize them" — the
// v2.1.0 drag could only REORDER the flat list, so the packer's
// row-major flow could never stack 3 📈 macros beside 1 📊 ticker).
// The pointer's position IS the target cell (pointer → grid row/col
// from the geometry): the live preview snaps the dragged card there
// (or at the first free cell at/after it — painelFirstFreeFrom), the
// drop commits the positions sorted row-major (the reading order —
// the mobile stack and the ⚙️ lists read it). A cancelled drag (Esc,
// a drop outside) restores the pre-drag snapshot and saves NOTHING
// (claude 1 — the v2.1.0 dragend-always-commits saved the
// half-dragged order you were escaping). [v2.1.5 · F1] TOUCH rides a
// parallel POINTER-EVENT flow now (the HTML5 drag events still never
// fire for a finger — the F1 block inside initPainelDrag).
var _pnlDrag = null;   // { card, entryId, snapshot, pointerId?, dropped? }

function painelOrderMsg(text) {
  var el = document.getElementById('painel-order-msg');
  if (!el) {
    el = document.createElement('div');
    el.id = 'painel-order-msg';
    el.className = 'painel-order-msg';
    el.setAttribute('role', 'status');
    document.body.appendChild(el);
  }
  el.textContent = text;
  el.classList.add('is-on');
  clearTimeout(el._t);
  el._t = setTimeout(function() {
    el.classList.remove('is-on');
  }, 1800);
}

// ═══ [v2.1.5 · F3] THE ONE-LEVEL LAYOUT UNDO STACK ═══════════════════════
// The ⚙️ box's ↩️ button: every layout save in this file (the grid
// drag/resize commits through painelDragCommit, the ✕ hide, the ⚙️ box's
// own putLayout saves and the toolbar's reset/paste) pushes the
// PRE-CHANGE arrangement here first — ONE slot only, in memory +
// localStorage (a reload keeps the undo alive). The restore PUTs it
// back and clears the slot: undo is a single step, deliberately (a
// full history stack is a job for the server, not a localStorage key).
window.__pnlPushUndo = function(layout) {
  if (!layout || !layout.length) return;   // nothing to restore
  try {
    var json = JSON.stringify(layout);
    window.__pnlUndoLayout = json;
    try {
      localStorage.setItem('pnlUndoLayout', json);
    } catch (err2) { /* private mode / quota — the memory copy stands */ }
  } catch (err) { /* never happens with layout entries — cyclic guard */ }
};
window.__pnlPopUndo = function() {
  if (window.__pnlUndoLayout) return window.__pnlUndoLayout;
  try {
    return localStorage.getItem('pnlUndoLayout') || null;
  } catch (err) { return null; }
};
window.__pnlClearUndo = function() {
  window.__pnlUndoLayout = null;
  try { localStorage.removeItem('pnlUndoLayout'); } catch (err) { /* noop */ }
};

// The pointer's target cell on the grid — the geometry math (the
// columns are 1fr each + the gap; the rows are the fixed 92px unit +
// the gap). The row clamps to the occupied band + 1 (a release below
// the grid = "after everything", never a grid thousands of rows
// tall); the column clamps to the live count.
function painelCellFromPointer(e, layout) {
  var grid = document.getElementById('home-grid');
  var cols = homeGridCols();
  var row = 1, col = 1;
  if (grid) {
    var rect = grid.getBoundingClientRect();
    var cs = getComputedStyle(grid);
    var gap = parseFloat(cs.columnGap) || 16;
    var rowH = (parseFloat(cs.gridAutoRows) || 92) + gap;
    var cellW = (rect.width - (cols - 1) * gap) / cols;
    if (cellW > 0) {
      col = Math.floor((e.clientX - rect.left) / (cellW + gap)) + 1;
      row = Math.floor((e.clientY - rect.top) / rowH) + 1;
    }
    // the occupied band's end — a below-the-grid release lands one
    // row under the last widget.
    // [v2.1.5 · B2] the band reads the LAYOUT THE CALLER PASSES while a
    // drag is live (the drag-start snapshot): the old window._pnlApplied
    // read was the PREVIOUS PREVIEW's resolved set — already mutated by
    // the last dragover — so the row clamp moved with the pointer's own
    // trail and the same release point could land different cells
    // depending on where the finger had already been (path-dependent).
    // Idle callers keep the applied set: the last thing on screen.
    var band = layout || window._pnlApplied || [];
    var maxRow = 1;
    band.forEach(function(x) {
      var end = (x.row || 1) + painelTracks(x) - 1;
      if (end > maxRow) maxRow = end;
    });
    row = Math.max(1, Math.min(row, maxRow + 1));
    col = Math.max(1, Math.min(col, cols));
  }
  return { row: row, col: col };
}

// Restore the pre-drag snapshot (a cancelled drag): the live entries
// get their saved positions back, nothing saved anywhere.
function painelRestoreSnapshot() {
  if (!_pnlDrag || !_pnlDrag.snapshot) return;
  var byId = {};
  _pnlDrag.snapshot.forEach(function(e) { byId[e.id] = e; });
  (window._homeData && window._homeData.layout || []).forEach(function(e) {
    var snap = byId[e.id];
    if (snap) {
      e.row = snap.row; e.col = snap.col;
      e.width = snap.width; e.height = snap.height;
    }
  });
  applyPainelLayout();
}

function painelDragCommit() {
  if (!_pnlDrag) return;
  var card = _pnlDrag.card;
  var snapshot = _pnlDrag.snapshot || null;
  _pnlDrag = null;
  card.classList.remove('painel-src');
  var layout = (window._homeData && window._homeData.layout) || [];
  if (!layout.length) return;
  // [v2.1.5 · F3] the drag's own undo entry: the PRE-CHANGE arrangement
  // is the drag-start snapshot (the live layout is already the new one
  // the preview built). The resize commit rides this same path.
  if (snapshot && snapshot.length) window.__pnlPushUndo(snapshot);
  // the section rides the id's prefix (macro:/ticker:/ranking:/alert:)
  // — the GLOBAL identity never changes when a widget moves.
  layout.forEach(function(e) {
    e.section = (e.id.split(':', 2)[0]) || e.section || 'macro';
  });
  // the ORDER = the row-major reading of the positions (the mobile
  // stack and the ⚙️ lists read it; the next flow re-pack — a narrow
  // window, a ⚙️ reorder — degrades gracefully through it).
  layout.sort(function(a, b) {
    return (a.row || 1) - (b.row || 1) ||
      (a.col || 1) - (b.col || 1) ||
      (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  });
  // the DOM follows the new reading order (the mobile stack + tab
  // order read the DOM; the desktop placement is inline-style-driven
  // either way).
  var grid2 = document.getElementById('home-grid');
  if (grid2) {
    layout.forEach(function(e) {
      var el = grid2.querySelector('[data-painel-id="' +
        String(e.id).replace(/"/g, '\\"') + '"]');
      if (el) grid2.appendChild(el);
    });
  }
  fetch('/api/webui/settings', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    // [v2.1.2] mistral L-O5 — the legacy slices ride the drag commit's
    // own PUT (derived from the flat order's section prefixes): a user
    // who arranges EXCLUSIVELY by dragging leaves the seed fresh too —
    // delete painel.layout = reset to what you SEE, never to a
    // months-old order.
    body: JSON.stringify({
      'painel.layout': layout,
      'home.kpis': layout.filter(function(e) {
        return e.id.indexOf('macro:') === 0;
      }).map(function(e) { return e.id.slice(6); }),
      'home.ticker_kpis': layout.filter(function(e) {
        return e.id.indexOf('ticker:') === 0;
      }).map(function(e) { return e.id.slice(7); }),
      'home.cards': layout.filter(function(e) {
        return e.id.indexOf('ranking:') === 0;
      }).map(function(e) { return e.id.slice(8); }),
    })
  })
    .then(function(r) { return r.json(); })
    .then(function(j) {
      painelOrderMsg(j && j.ok
        ? '✅ Grid salvo' : '⚠️ Não foi possível salvar o grid');
    })
    .catch(function() { painelOrderMsg('⚠️ Erro de rede ao salvar o grid'); });
}

function initPainelDrag() {
  if (document.body._pnlDragBooted) return;
  document.body._pnlDragBooted = true;

  document.body.addEventListener('dragstart', function(e) {
    var grip = e.target && e.target.closest
      ? e.target.closest('.painel-drag') : null;
    if (!grip) return;
    var card = grip.closest('[data-painel-id]');
    var grid = card && card.closest('#home-grid');
    if (!card || !grid) { e.preventDefault(); return; }
    // the pre-drag snapshot — dragend without a drop restores it (a
    // cancelled drag never saved).
    var snapshot = ((window._homeData && window._homeData.layout) || [])
      .map(function(x) {
        var c = {};
        for (var k in x) c[k] = x[k];
        return c;
      });
    _pnlDrag = { card: card,
                 entryId: card.getAttribute('data-painel-id') || '',
                 snapshot: snapshot };
    card.classList.add('painel-src');
    try {
      e.dataTransfer.effectAllowed = 'move';
      e.dataTransfer.setData('text/plain', _pnlDrag.entryId);
    } catch (err) { /* IE-era guard */ }
  });

  document.body.addEventListener('dragover', function(e) {
    if (!_pnlDrag) return;
    var grid = document.getElementById('home-grid');
    if (!grid) return;
    // the pointer only drives the placement while it is over the grid
    // band (the grid itself or any card inside it — the cards do not
    // block the geometry math).
    var overGrid = e.target && e.target.closest
      ? e.target.closest('#home-grid') : null;
    if (!overGrid) return;
    e.preventDefault();                    // allow the drop
    // [v2.1.3 · openai 5] THE PREVIEW REBUILDS FROM THE SNAPSHOT: the
    // old flow ran painelPlaceAt on the LIVE window._homeData.layout —
    // already mutated by the previous dragover — so the evictions
    // accumulated along the pointer's TRAIL (drag a big card over a
    // second one, move away, drop: the second one stayed evicted even
    // though the final footprint never touched it). Each dragover now
    // starts from a FRESH clone of the drag-start snapshot, so the
    // preview (and the drop) depend only on the start and the pointer
    // cell — path-independent, deterministic.
    var layout = (_pnlDrag.snapshot || []).map(function(x) {
      var c = {};
      for (var k in x) c[k] = x[k];
      return c;
    });
    window._homeData.layout = layout;     // the drop commits THIS preview
    var me = null;
    layout.forEach(function(x) {
      if (x.id === _pnlDrag.entryId) me = x;
    });
    if (!me) return;
    var cols = homeGridCols();
    // [v2.1.5 · B2] the SNAPSHOT's own band, never the previous
    // preview's applied set — the clamp stays fixed for the whole drag.
    var target = painelCellFromPointer(e, _pnlDrag.snapshot);
    // [v2.1.2] the evict-and-place preview: the card snaps AT the
    // pointer's cell (never a far-off first-free flight) and the
    // covered widgets flow live — the drop commits exactly this.
    painelPlaceAt(layout, me, target, cols);
    applyPainelLayout();
  });

  document.body.addEventListener('drop', function(e) {
    if (!_pnlDrag) return;
    e.preventDefault();
    _pnlDrag.dropped = true;
    painelDragCommit();
  });
  document.body.addEventListener('dragend', function() {
    if (!_pnlDrag) return;
    // claude 1 — no drop (Esc, outside the grid): restore the pre-drag
    // arrangement and save NOTHING.
    if (!_pnlDrag.dropped) {
      painelRestoreSnapshot();
      var cancelledCard = _pnlDrag.card;
      _pnlDrag = null;
      if (cancelledCard) cancelledCard.classList.remove('painel-src');
      painelOrderMsg('↩️ Arrasto cancelado — nada salvo');
      return;
    }
    painelDragCommit();
  });
  // A grip CLICK never opens the card's link (the grip is inside the
  // anchor — only the drag starts here).
  document.body.addEventListener('click', function(e) {
    var grip = e.target && e.target.closest
      ? e.target.closest('.painel-drag') : null;
    if (grip) { e.preventDefault(); e.stopPropagation(); }
  }, true);

  // ═══ [v2.1.5 · F1] THE TOUCH DRAG — POINTER EVENTS ════════════════════
  // The user's report: "the pointer events never fire on touch — the
  // ◢/⠿ grips stay mouse-only today". The move-drag rides HTML5 DnD
  // (dragstart/dragover/drop/dragend) and no mobile browser fires
  // those for a finger. The touch flow mirrors it on POINTER EVENTS:
  // pointerdown on the ⠿ grip (pointerType 'touch'/'pen' ONLY — the
  // mouse keeps the HTML5 path, so the two flows never double-fire)
  // locks the SAME _pnlDrag state the dragstart handler builds;
  // pointermove runs the EXACT preview the dragover handler runs (a
  // fresh snapshot clone → painelPlaceAt → applyPainelLayout — one
  // placement engine, two event sources); pointerup INSIDE the grid
  // element commits through painelDragCommit, outside it (or a
  // pointercancel) restores the snapshot and saves NOTHING (the drag's
  // own contract). The grip carries touch-action:none (the CSS) +
  // setPointerCapture so the browser never steals the gesture for
  // scrolling — that is why the GRID itself keeps its default
  // touch-action (the page must still scroll from the Painel).
  document.body.addEventListener('pointerdown', function(e) {
    if (e.pointerType !== 'touch' && e.pointerType !== 'pen') return;
    var grip = e.target && e.target.closest
      ? e.target.closest('.painel-drag') : null;
    if (!grip) return;
    if (_pnlDrag || _pnlResize) return;  // a live gesture owns the state
    var card = grip.closest('[data-painel-id]');
    var grid = card && card.closest('#home-grid');
    if (!card || !grid) return;
    e.preventDefault();                  // no scroll, no compat click
    // the same pre-drag snapshot the dragstart handler clones.
    var snapshot = ((window._homeData && window._homeData.layout) || [])
      .map(function(x) {
        var c = {};
        for (var k in x) c[k] = x[k];
        return c;
      });
    _pnlDrag = { card: card,
                 entryId: card.getAttribute('data-painel-id') || '',
                 snapshot: snapshot,
                 pointerId: e.pointerId };
    card.classList.add('painel-src');
    try { grip.setPointerCapture(e.pointerId); } catch (err) { /* noop */ }
  });

  document.body.addEventListener('pointermove', function(e) {
    // the touch flow only (the HTML5 dragover owns the mouse): the
    // pointerdown-locked pointerId, never another finger's move.
    if (!_pnlDrag || _pnlDrag.pointerId == null) return;
    if (e.pointerId !== _pnlDrag.pointerId) return;
    var grid = document.getElementById('home-grid');
    if (!grid) return;
    e.preventDefault();                  // keep the page from scrolling
    // the SAME preview the dragover handler runs — the snapshot clone,
    // the evict-and-place, the live apply. painelCellFromPointer's own
    // clamp keeps a finger outside the grid band a legal cell.
    var layout = (_pnlDrag.snapshot || []).map(function(x) {
      var c = {};
      for (var k in x) c[k] = x[k];
      return c;
    });
    window._homeData.layout = layout;    // the release commits THIS preview
    var me = null;
    layout.forEach(function(x) {
      if (x.id === _pnlDrag.entryId) me = x;
    });
    if (!me) return;
    var cols = homeGridCols();
    var target = painelCellFromPointer(e, _pnlDrag.snapshot);
    painelPlaceAt(layout, me, target, cols);
    applyPainelLayout();
  });

  function _pnlTouchCancel() {
    painelRestoreSnapshot();
    var cancelledCard = _pnlDrag && _pnlDrag.card;
    _pnlDrag = null;
    if (cancelledCard) cancelledCard.classList.remove('painel-src');
    painelOrderMsg('↩️ Arrasto cancelado — nada salvo');
  }

  document.body.addEventListener('pointerup', function(e) {
    if (!_pnlDrag || _pnlDrag.pointerId == null) return;
    if (e.pointerId !== _pnlDrag.pointerId) return;
    e.preventDefault();
    var grid = document.getElementById('home-grid');
    var inside = false;
    if (grid) {
      var rect = grid.getBoundingClientRect();
      inside = e.clientX >= rect.left && e.clientX <= rect.right &&
        e.clientY >= rect.top && e.clientY <= rect.bottom;
    }
    if (inside) {
      _pnlDrag.dropped = true;           // the dragend guard's own flag
      painelDragCommit();
    } else {
      _pnlTouchCancel();
    }
  });

  document.body.addEventListener('pointercancel', function(e) {
    if (!_pnlDrag || _pnlDrag.pointerId == null) return;
    if (e.pointerId !== _pnlDrag.pointerId) return;
    _pnlTouchCancel();
  });

  // ═══ [v2.1.5 · F2] THE ✕ HIDE BUTTON (the card's top-right corner) ═══
  // The user's ask: "i want to move the icon to move widget from right
  // to left side, and add an X on right top side to [hide]". The ⠿
  // grip moved to the TOP-LEFT corner; this ✕ takes its old spot and
  // HIDES the widget — the ⚙️ Gerenciar Painel's 🗑️ own action, right
  // on the card: the id leaves painel.layout (+ the legacy slices
  // derived from the remaining entries — painelDragCommit's own body
  // shape) and the home refetches. Hide ≠ drag: the click never opens
  // the card's link and never starts anything (stopPropagation too —
  // the grip click guard above is a different element's).
  document.body.addEventListener('click', function(e) {
    var btn = e.target && e.target.closest
      ? e.target.closest('.painel-hide') : null;
    if (!btn) return;
    e.preventDefault();
    e.stopPropagation();
    var card = btn.closest('[data-painel-id]');
    var id = card ? (card.getAttribute('data-painel-id') || '') : '';
    var layout = (window._homeData && window._homeData.layout) || [];
    if (!id || !layout.length) return;
    var kept = layout.filter(function(x) { return x && x.id !== id; });
    // [v2.1.5 · F3] the pre-hide arrangement rides the one-level undo
    // stack (the ✕ is a layout save too).
    window.__pnlPushUndo(layout);
    fetch('/api/webui/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        'painel.layout': kept,
        'home.kpis': kept.filter(function(x) {
          return x.id.indexOf('macro:') === 0;
        }).map(function(x) { return x.id.slice(6); }),
        'home.ticker_kpis': kept.filter(function(x) {
          return x.id.indexOf('ticker:') === 0;
        }).map(function(x) { return x.id.slice(7); }),
        'home.cards': kept.filter(function(x) {
          return x.id.indexOf('ranking:') === 0;
        }).map(function(x) { return x.id.slice(8); }),
      })
    })
      .then(function(r) { return r.json(); })
      .then(function(j) {
        if (j && j.ok) {
          painelOrderMsg('✅ Widget oculto — volta pelo ⚙️ Gerenciar Painel');
          _homeReq = null;               // the memo busts — the card leaves
          loadHomeData();
        } else {
          painelOrderMsg('⚠️ Não foi possível ocultar o widget');
        }
      })
      .catch(function() { painelOrderMsg('⚠️ Erro de rede ao ocultar o widget'); });
  });

  // [v2.1.4] THE 📅 CARDS' TAB SWITCH — Minha carteira ↔ Todos, client
  // side (both lists ship in the one home payload; the choice rides
  // _alertTabState and survives re-renders). The switch re-renders just
  // THIS card's own body from window._homeData's card data — no
  // refetch, no grid re-pack.
  // [v2.1.8] the ⚠️ card's own ✓ pago button left with the card (this
  // round's removal) — the IR table's own toggle keeps managing the
  // months, one home.
  document.body.addEventListener('click', function(e) {
    var btn = e.target && e.target.closest
      ? e.target.closest('.home-alert-tab') : null;
    if (!btn) return;
    e.preventDefault();
    e.stopPropagation();
    var parts = String(btn.getAttribute('data-alert-tab') || '').split('|');
    var cardKey = parts.shift() || '';
    var tabKey = parts.join('|');
    if (!cardKey || !tabKey) return;
    var el = btn.closest('[data-painel-id]');
    if (!el) return;
    var cardData = null;
    ((window._homeData && window._homeData.alert_cards) || [])
      .forEach(function(c) {
        if (c && c.key === cardKey) cardData = c;
      });
    if (!cardData || !cardData.tabs) return;
    var tab = null;
    cardData.tabs.forEach(function(t) {
      if (t && t.key === tabKey) tab = t;
    });
    if (!tab) return;
    _alertTabState[cardKey] = tabKey;
    var body = el.querySelector('.home-alert-body');
    if (body) body.innerHTML = homeAlertBodyHtml(cardData, tab);
    Array.prototype.forEach.call(
      el.querySelectorAll('.home-alert-tab'), function(b) {
        var on = b === btn;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-selected', on ? 'true' : 'false');
      });
  });
}

// ═══ [v2.1.3] THE GRID PAINEL'S RESIZE GRIP — POINTER-BASED ═══════════════
// The user's ask ("as we can grab top right corner to move widget, i
// want to ass so right botton corver we rezise the widget"): the ◢
// grip on the bottom-right corner drags the card's SIZE — the width
// follows the column under the pointer (1..cols, clamped to the
// grid's right edge), the height follows the pixel delta in row
// units (0,5 steps, 1–9 — the ⚙️ select's own language). The card
// claims its cell FIRST in the pack while resizing (an overlapped
// earlier-in-order neighbor must not evict the card being resized);
// the overlapped widgets flow live through the packer's own
// keep-positions pass. Release commits through painelDragCommit's
// own order+PUT flow; Esc / pointercancel restores the snapshot and
// saves NOTHING (the drag's own contract, mirrored).
var _pnlResize = null;   // { card, entryId, snapshot, startY, startH,
                         //   cellW, gap, unitPx, cols, moved }

function _pnlResizeLayout() {
  return (window._homeData && window._homeData.layout) || [];
}

function _pnlResizeFind(id) {
  var me = null;
  _pnlResizeLayout().forEach(function(x) {
    if (x && x.id === id) me = x;
  });
  return me;
}

function initPainelResize() {
  if (document.body._pnlResizeBooted) return;
  document.body._pnlResizeBooted = true;

  document.body.addEventListener('pointerdown', function(e) {
    var grip = e.target && e.target.closest
      ? e.target.closest('.painel-resize') : null;
    if (!grip) return;
    if (e.button !== 0) return;          // the primary pointer only
    // [v2.1.5 · F1] mutual exclusion with the TOUCH drag: a second
    // finger must not start a resize under a live drag's feet (both
    // write window._homeData.layout — one gesture at a time).
    if (_pnlDrag) return;
    var card = grip.closest('[data-painel-id]');
    var grid = card && card.closest('#home-grid');
    if (!card || !grid) return;
    var me = _pnlResizeFind(card.getAttribute('data-painel-id') || '');
    if (!me) return;
    e.preventDefault();
    // the geometry the pointer math needs (the grid's own computed
    // style — the 38px half-unit track and the gap; the row unit is
    // 2 tracks + 2 gaps, the 0,5 step is 1 track + 1 gap).
    var rect = grid.getBoundingClientRect();
    var cs = getComputedStyle(grid);
    var gap = parseFloat(cs.columnGap) || 16;
    var trackH = parseFloat(cs.gridAutoRows) || 38;
    var cols = homeGridCols();
    var cellW = (rect.width - (cols - 1) * gap) / cols;
    var snapshot = _pnlResizeLayout().map(function(x) {
      var c = {};
      for (var k in x) c[k] = x[k];
      return c;
    });
    _pnlResize = { card: card, entryId: me.id, snapshot: snapshot,
                   startY: e.clientY, startH: painelHeightFor(me),
                   cellW: cellW, gap: gap,
                   unitPx: 2 * trackH + 2 * gap,
                   cols: cols, moved: false };
    card.classList.add('painel-resizing');
    try { grip.setPointerCapture(e.pointerId); } catch (err) { /* noop */ }
  });

  document.body.addEventListener('pointermove', function(e) {
    if (!_pnlResize) return;
    var r = _pnlResize;
    var me = _pnlResizeFind(r.entryId);
    if (!me) return;
    // WIDTH — the column count under the pointer, measured from the
    // card's own left edge (the right edge follows the pointer,
    // snapping to the nearest column edge).
    var cardRect = r.card.getBoundingClientRect();
    var dx = Math.max(0, e.clientX - cardRect.left);
    var span = Math.round((dx + r.gap / 2) / (r.cellW + r.gap));
    var colStart = (me.col || 1);
    var maxSpan = r.cols - colStart + 1;
    span = Math.max(1, Math.min(span, maxSpan));
    // HEIGHT — the pixel delta in row units (0,5 steps), 1–9.
    var dy = e.clientY - r.startY;
    var h = r.startH + Math.round((dy / r.unitPx) * 2) / 2;
    h = Math.max(1, Math.min(9, h));
    var w = (span >= r.cols) ? 'full' : span;
    if (me.width !== w || me.height !== h) {
      me.width = w;
      me.height = h;
      r.moved = true;
      // the resized card claims its cell FIRST (an overlapped
      // EARLIER-in-order neighbor must not evict the card being
      // resized — the packer keeps positions in flat order, so the
      // resized entry rides the head while the preview is live).
      window._homeData.layout = [me].concat(
        _pnlResizeLayout().filter(function(x) { return x !== me; }));
      applyPainelLayout();
    }
  });

  function _pnlResizeEnd(commit) {
    if (!_pnlResize) return;
    var r = _pnlResize;
    _pnlResize = null;
    r.card.classList.remove('painel-resizing');
    if (!commit || !r.moved) {
      // Esc / cancel (or a no-op press) — restore the pre-resize
      // arrangement, save NOTHING (the drag's own contract).
      var byId = {};
      r.snapshot.forEach(function(e) { byId[e.id] = e; });
      _pnlResizeLayout().forEach(function(e) {
        var snap = byId[e.id];
        if (snap) {
          e.row = snap.row; e.col = snap.col;
          e.width = snap.width; e.height = snap.height;
        }
      });
      applyPainelLayout();
      if (!commit) painelOrderMsg('↩️ Redimensionamento cancelado — nada salvo');
      return;
    }
    // the release commits the drag's own flow (the row-major order +
    // the PUT + the toast) — the packer already resolved the overlaps
    // live, so the commit is exactly what the screen shows.
    _pnlDrag = { card: r.card, entryId: r.entryId,
                 snapshot: r.snapshot, dropped: true };
    painelDragCommit();
    painelOrderMsg('✅ Tamanho salvo');
  }

  document.body.addEventListener('pointerup', function() {
    if (_pnlResize) _pnlResizeEnd(true);
  });
  document.body.addEventListener('pointercancel', function() {
    if (_pnlResize) _pnlResizeEnd(false);
  });
  document.body.addEventListener('keydown', function(e) {
    if (e.key === 'Escape' && _pnlResize) _pnlResizeEnd(false);
  });

  // A resize-grip CLICK never opens the card's link (the grip is
  // inside the anchor — only the resize starts here).
  document.body.addEventListener('click', function(e) {
    var grip = e.target && e.target.closest
      ? e.target.closest('.painel-resize') : null;
    if (grip) { e.preventDefault(); e.stopPropagation(); }
  }, true);
}

// The attach: one live observer on the CURRENT #home-grid — a
// no-reload main-tab arrival replaces the element, so every settle
// re-ensures (idempotent: skip when the live node is already watched).
var _homeGridRO = null;
var _homeGridWatched = null;
var _homeGridRaf = 0;
function initHomeGridsSync() {
  var grid = document.getElementById('home-grid');
  if (!grid) return;
  syncHomeGrids();
  // [v2.0.18] the Painel's own drag-and-drop boots with the grids
  // (one listener set per process, delegated on the body).
  initPainelDrag();
  // [v2.1.3] the resize grip's pointer system boots with it (same
  // one-listener-set-per-process contract).
  initPainelResize();
  if (_homeGridWatched === grid) return;
  if (typeof ResizeObserver !== 'undefined') {
    if (_homeGridRO) { try { _homeGridRO.disconnect(); } catch (err) { /* noop */ } }
    _homeGridRO = new ResizeObserver(function() {
      // rAF-coalesced: the observer fires on every pixel; one write
      // per frame is all the CSS var needs.
      if (_homeGridRaf) return;
      _homeGridRaf = requestAnimationFrame(function() {
        _homeGridRaf = 0;
        syncHomeGrids();
        // [v2.1.0] the grid re-applies with the same frame (a width
        // change moves the live column count — the saved coordinates
        // that now overflow re-pack from the flat order).
        applyPainelLayout();
      });
    });
    _homeGridRO.observe(grid);
    _homeGridWatched = grid;
  } else if (!_homeGridWatched) {
    _homeGridWatched = grid;
    window.addEventListener('resize', function() {
      syncHomeGrids();
      applyPainelLayout();
    });
  }
}

// ── Generic table click-sort [WebUI v1.8] ─────────────────────────────────
// Server table sections can carry `sortable: true` (extra key the contract
// ignores — same mechanism as pair_with_next). Those tables render their
// headers as .val-sortable buttons; ONE delegated listener reorders the
// tbody rows by the clicked column, parsing PT-BR formatted cells
// ("R$ 1.234,56" → 1234.56, "4,19%" → 4.19, compact BRL "R$ 4,27 bi" →
// 4.27e9, dates — ISO, dd/mm/yyyy, dd/mm/yy and BR month labels (jun/2026)
// — chronologically, tooltip ⓘ markers stripped, "-" always last).
// Benefits every tab that marks a table sortable, not just Opções.
function _valSortKey(cell) {
  if (cell === undefined || cell === null) return null;
  var el = cell.querySelector ? cell : null;
  // [v2.0.10] data-sort-value WINS over textContent (the external
  // review's 1.6): a cell that renders TWO numbers ("+3 1.200" — the
  // delta before the count) sorts by the embedded value, not by a
  // fabricated parse of the whole text. The attribute's text falls
  // through the SAME parsers below (BR numbers, dates, months — no
  // second parser to drift).
  var dsv = (el && el.getAttribute)
    ? el.getAttribute('data-sort-value') : null;
  var text = (dsv !== null && String(dsv).trim() !== '')
    ? String(dsv)
    : (el ? el.textContent : String(cell)).replace(/\s*ⓘ/g, '').trim();
  if (!text || text === '-' || text === '—') return null;
  // [v2.0.8] Signed + quantified values read as numbers — the external
  // review's finding: a leading '+' ("+1,25%", "+R$ 1.234,56") or a
  // trailing quantifier (" p.p.", " a.a.", "x", "dias") fell through
  // to lexicographic order, so the poupança difference column sorted
  // wrong (and mixed numeric/string pairs made the comparator
  // intransitive). Strip them before the parsers below.
  if (text.charAt(0) === '+') text = text.slice(1).trim();
  text = text.replace(/\s*(?:p\.p\.|a\.a\.|dias)\s*$/i, '').replace(/\s*x$/i, '');
  var m = String(text).match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (m) return {num: Date.parse(m[0]) / 1e13, str: m[0], isNum: true};
  // [v1.10] Month keys — "YYYY-MM" and BR month labels ("jun/2026") —
  // sorted chronologically (lexicographic would put "abr/2025" before
  // "dez/2024" and "2025-9" issues aside, keep it explicit).
  var ym = String(text).match(/^(\d{4})-(\d{2})$/);
  if (ym) return {num: (Number(ym[1]) * 12 + Number(ym[2])) / 1e5, str: text, isNum: true};
  var brm = String(text).match(/^(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)\/(\d{4})$/i);
  if (brm) {
    var mi = ['jan','fev','mar','abr','mai','jun','jul','ago','set','out','nov','dez'].indexOf(brm[1].toLowerCase());
    return {num: (Number(brm[2]) * 12 + mi + 1) / 1e5, str: text, isNum: true};
  }
  // [v1.8 fix1] BR dates (tables render dd/mm/yyyy since the fix; the
  // maturity pills / heatmap headers use the 2-digit year). Reordered to
  // ISO so Date.parse sorts them chronologically — a plain string compare
  // would put "01/12/2026" before "05/01/2024" (day-first isn't sortable).
  var br = String(text).match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
  if (br) return {num: Date.parse(br[3] + '-' + br[2] + '-' + br[1]) / 1e13, str: text, isNum: true};
  var br2 = String(text).match(/^(\d{2})\/(\d{2})\/(\d{2})$/);
  if (br2) return {num: Date.parse('20' + br2[3] + '-' + br2[2] + '-' + br2[1]) / 1e13, str: text, isNum: true};
  // [v1.10] Compact BRL ("R$ 4,27 bi" / "R$ 225,94 mi" / "R$ 1.234 mil" /
  // "R$ -4,25 bi") — the suffix multiplies; a plain string compare would
  // put "R$ 1,39 bi" before "R$ 22,40 mi" and "R$ 133,50 mi" before
  // "R$ 75,00 mi". "mil" must alternate before "mi" or it never matches.
  var cb = String(text).match(/^R\$\s*(-?[\d.]+(?:,\d+)?)\s*(tri|bi|mil|mi)\s*$/i);
  if (cb) {
    var mult = {tri: 1e12, bi: 1e9, mil: 1e3, mi: 1e6}[cb[2].toLowerCase()];
    var cv = parseFloat(cb[1].replace(/\./g, '').replace(',', '.'));
    if (!isNaN(cv)) return {num: cv * mult, str: text, isNum: true};
  }
  var s = text.replace(/^R\$\s*/, '').replace(/%/g, '').replace(/\s/g, '');
  if (/^-?\d{1,3}(\.\d{3})+(,\d+)?$/.test(s)) s = s.replace(/\./g, '').replace(',', '.');
  else if (/^-?\d+,\d+$/.test(s)) s = s.replace(',', '.');
  else if (/^-?\d+(\.\d+)?$/.test(s)) { /* already plain */ }
  else return {str: text, isNum: false};
  var n = parseFloat(s);
  return isNaN(n) ? {str: text, isNum: false} : {num: n, str: text, isNum: true};
}

function initValTableSort() {
  document.body.addEventListener('click', function(e) {
    var th = e.target && e.target.closest
      ? e.target.closest('th.val-sortable') : null;
    if (!th) return;
    var table = th.closest('table');
    if (!table || !table.tBodies.length) return;
    var col = Array.prototype.indexOf.call(th.parentNode.children, th);
    if (col < 0) return;
    var dir = (table.getAttribute('data-sort-col') === String(col) &&
               table.getAttribute('data-sort-dir') === 'asc') ? -1 : 1;
    table.setAttribute('data-sort-col', String(col));
    table.setAttribute('data-sort-dir', dir > 0 ? 'asc' : 'desc');
    var tbody = table.tBodies[0];
    var rows = Array.prototype.slice.call(tbody.rows);
    rows.sort(function(a, b) {
      var ka = _valSortKey(a.cells[col]);
      var kb = _valSortKey(b.cells[col]);
      if (ka === null && kb === null) return 0;
      if (ka === null) return 1;    // empties always last
      if (kb === null) return -1;
      if (ka.isNum && kb.isNum) return (ka.num - kb.num) * dir;
      return ka.str.localeCompare(kb.str, 'pt-BR') * dir;
    });
    rows.forEach(function(r) { tbody.appendChild(r); });
    // [v2.1.4] the IR drill-down rows are POSITIONAL (they belong under
    // their own month row) — a re-sort detaches them; closing (a
    // click reopens) beats a detail row stranded under another month.
    Array.prototype.forEach.call(
      tbody.querySelectorAll('tr.ir-detail-row'), function(r) { r.remove(); });
    // [v2.1.5] the IR in-progress sub-note rows are POSITIONAL TOO (the
    // month row's own footnote) — but unlike the drill-down they carry
    // their month on the row (data-subnote-for), so a re-sort RE-SEATS
    // each one under its own month row instead of dropping the
    // "previsão" line (the user sorted the table; the note didn't ask
    // to vanish — it only goes when its month row itself is gone).
    Array.prototype.forEach.call(
      tbody.querySelectorAll('tr.ir-subnote-row'), function(r) {
        var mk = r.getAttribute('data-subnote-for') || '';
        var host = null;
        for (var i = 0; i < tbody.rows.length; i++) {
          var tr = tbody.rows[i];
          if (tr.classList.contains('ir-subnote-row') || !tr.cells.length) continue;
          if ((tr.cells[0].getAttribute('data-sort-value') || '') === mk) {
            host = tr;
            break;
          }
        }
        if (host) host.parentNode.insertBefore(r, host.nextSibling);
        else r.remove();
      });
    Array.prototype.forEach.call(th.parentNode.children, function(h) {
      // [v2.0.7] A header with its own .th-arrow span (the color-box
      // headers) reorders the span only — the legacy textContent rewrite
      // would clobber the box strip.
      var arrow = h.querySelector ? h.querySelector('.th-arrow') : null;
      if (arrow) { arrow.textContent = h === th ? (dir > 0 ? ' ▲' : ' ▼') : ''; return; }
      var base = h.textContent.replace(/\s*[▲▼]\s*$/, '');
      if (h === th) base += dir > 0 ? ' ▲' : ' ▼';
      h.textContent = base;
    });
  });
}

// ── [v2.0.6] The hover-prefetch is RETIRED ───────────────────────────────
// The v1.5 fix1 fired a pane's engine computation on every mouseover of
// its pill (data-lazy + prefetchSubtab): moving the pointer down a pill
// bar started EVERY pane's build — on a machine where the first builds
// are heavy, the server spent minutes on panes nobody clicked ("try to
// at the end load extra pages from next subtab"), competing with the
// loads the user actually wanted ("some pages are taking long to
// load"). The pills load on click now (the boot loaders); nothing
// fetches on hover. The data-lazy attributes left the templates in the
// same round — if a future family wants prefetch back, gate it on
// REAL intent (a settled ~300ms hover, cancelled on leave), never a
// bare mouseover.

// ═════════════════════════════════════════════════════════════════════════
// ── Carteira (portfolio) [WebUI v1.21 fix 1] ────────────────────────────────
// The DRILL-DOWN rework — the page IS the hierarchy:
//   👥 Usuários   landing: user cards with the totals of THEIR accounts
//                (per-user sums only, never across users) + ✏️ 🗑️ ➕
//   👤 Usuário   account cards (ativos, transações, patrimônio, lucro)
//                + the user's consolidated KPI row + ⭐ ✏️ 🗑️ ➕
//   🏦 Conta     the KPI row + posições/transações tables scoped to
//                THIS account + ➕ Transação (always relative).
// Header actions are contextual (one create per level), every dialog is
// dead-center, the tx form is BR-standard (money fills from the cents —
// 3,6 5 → 3,65; dd/mm/aaaa dates), sells may short (🚨 tooltip), price
// R$ 0,00 is a bonificação (⚠️ tooltip), and position rows carry the
// quick ✅ buy / ❌ sell that pre-fills ticker + account + qty.
// loadPortfolioWidget() renders the Painel: ⭐ Tickers Observados (its
// OWN box, first) then 💼 Minhas Carteiras (contas grouped by user,
// per-user subtotals). Both no-op away from their pages.
// ═════════════════════════════════════════════════════════════════════════

// [v2.1.5] The 🪙 Proventos view's CLIENT filter state — the type pills
// (type_key) + the heatmap drill-down month ("AAAA-MM"), module-scoped
// like _alertTabState: they must survive a renderProventos re-render
// AND a re-boot of the page's closure (a no-reload re-entry rebuilds
// initCarteiraPage's whole st — the filters stay put).
var _provFilterState = { type: '', month: '' };

// [v2.1.13] CARTEIRA VIEW URLS — the account level's subtabs are URLs
// now (/webui/carteira/conta/{id}/transacoes, …/proventos, …/evolucao …),
// the same contract the other pages already have (the user's ask: reload
// lands on the right tab, and a link can point at a specific view).
// slug ↔ view id (slug is what the URL carries; id is st.view's value).
var CART_VIEW_IDS = { posicoes: 'positions', transacoes: 'txs', caixa: 'caixa',
                       proventos: 'proventos', agenda: 'agenda', eventos: 'events',
                       evolucao: 'perf', alocacao: 'alloc' };
var CART_VIEW_SLUGS = { positions: 'posicoes', txs: 'transacoes', caixa: 'caixa',
                        proventos: 'proventos', agenda: 'agenda', events: 'eventos',
                        perf: 'evolucao', alloc: 'alocacao' };

function initCarteiraPage() {
  var root = document.getElementById('carteira-root');
  if (!root || root._booted) return;
  root._booted = true;

  var st = {
    users: [], accounts: [], watchlist: [], tickers: [],
    dir: null,          // GET /directory — users/user levels
    pos: null,          // GET /positions?scope=account:ID — account level
    level: readLevel(),
    view: readView(),
    // [v1.22.3] the ledger's own page + filters (GET /txs) — the
    // positions payload ships only page-1 + the count.
    txRows: null, txPage: 1, txPages: 1, txTotal: 0,
    txFilters: { ticker: '', type: '', from: '', to: '', q: '' },
    editUser: null, editAccount: null, editTx: null, editFund: null,
    editRec: null,        // [v2.0.11] id → the 🔁 rule being EDITED via the modal
    fundRows: null,        // [v2.0.9] id → movement row (the edit modal)
    storeError: null,   // [v1.22] degraded-store banner (corrupt file)
    pendingNote: null,  // [v1.22] {text, until} — post-mutation warnings
    undoTimer: null,    // [v1.22.3] the undo toast's expiry timer
  };

  function $(id) { return document.getElementById(id); }

  // [v1.22.4] NEVER "Unexpected token 'I'": any non-JSON answer (a
  // proxy error page, a plain-text 500) becomes a friendly PT-BR
  // error the caller's catch can render — the fetch itself only
  // rejects on network failure.
  function api(method, path, body) {
    return fetch('/api/webui/portfolio' + path, {
      method: method,
      headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    }).then(function(r) {
      return r.text().then(function(txt) {
        var j = null;
        try { j = JSON.parse(txt); } catch (e) { /* not JSON */ }
        if (j === null) {
          var msg = r.status === 500
            ? 'Erro interno do servidor (resposta não-JSON) — veja o log do sistema (📜).'
            : 'Resposta inválida do servidor (HTTP ' + r.status + ').';
          var err = new Error(msg);
          err.status = r.status;
          throw err;
        }
        return { ok: r.ok, j: j };
      });
    });
  }

  function fieldErrs(modal, j) {
    var errs = (j && j.errors) || {};
    modal.querySelectorAll('.cart-err').forEach(function(el) {
      var key = el.getAttribute('data-err');
      var msg = errs[key];
      el.hidden = !msg;
      el.textContent = msg || '';
    });
    return Object.keys(errs).length ? errs : null;
  }

  // ── level plumbing (👥 users → 👤 user → 🏦 account) ──────────────────
  // [v1.21 fix 2] Entering via the sidebar ALWAYS lands on 👥 Usuários —
  // the old localStorage scope restored the last-visited user/account on
  // every entry. The Painel's conta rows still deep-link: they set a
  // ONE-SHOT sessionStorage key right before navigating (consumed and
  // removed here, so a refresh after landing also goes to the users page).
  // [WebUI 2.0.1] THE URL CONTRACT — the levels are URLs now
  // (/webui/carteira, /webui/carteira/usuario/{id}, /webui/carteira/
  // conta/{id}): the route renders data-goto on the root (consumed
  // FIRST here), goto() pushState's the level URL, and the window-level
  // popstate handler (carteiraPop, registered once per process) switches
  // back/forward. The sessionStorage key stays as the Painel's fallback.
  function readLevel() {
    var g = (root.getAttribute('data-goto') || '').trim();
    root.removeAttribute('data-goto');
    if (g.indexOf('user:') === 0) return { kind: 'user', id: g.slice(5) };
    if (g.indexOf('account:') === 0) return { kind: 'account', id: g.slice(8) };
    var v = '';
    try {
      v = sessionStorage.getItem('webui_carteira_goto') || '';
      sessionStorage.removeItem('webui_carteira_goto');
    } catch (err) { /* storage disabled — plain users landing */ }
    if (v.indexOf('user:') === 0) return { kind: 'user', id: v.slice(5) };
    if (v.indexOf('account:') === 0) return { kind: 'account', id: v.slice(8) };
    return { kind: 'users' };
  }

  // [WebUI 2.0.1] The level's URL — 👥 /webui/carteira · 👤
  // /webui/carteira/usuario/{id} · 🏦 /webui/carteira/conta/{id}.
  // [v2.1.13] + the account level's VIEW segment — the active subtab
  // rides the URL (…/conta/{id}/transacoes); the default (positions)
  // carries NO segment (the canonical conta URL stays clean).
  function levelUrl(level) {
    if (level.kind === 'user') return '/webui/carteira/usuario/' + encodeURIComponent(level.id);
    if (level.kind === 'account') return '/webui/carteira/conta/' + encodeURIComponent(level.id);
    return '/webui/carteira';
  }

  function viewUrl(v) {
    var base = levelUrl(st.level);
    if (st.level.kind !== 'account') return base;
    var s = CART_VIEW_SLUGS[v];
    return (s && s !== 'posicoes') ? base + '/' + s : base;
  }

  // [v2.1.13] The boot's one-shot view (the route's data-view attribute,
  // consumed FIRST — same contract as data-goto above). An unknown slug
  // degrades to positions (the route already 302s unknown slugs, this
  // is the belt-and-braces).
  function readView() {
    var v = (root.getAttribute('data-view') || '').trim();
    root.removeAttribute('data-view');
    return CART_VIEW_IDS[v] || 'positions';
  }

  var _carteiraSilent = false;  // popstate switches WITHOUT pushing

  function goto(kind, id) {
    st.level = kind === 'users' ? { kind: 'users' }
             : { kind: kind, id: id };
    // [WebUI 2.0.1] The URL follows the level (a history entry per
    // drill-down/back-to-users — back/forward walks the levels).
    if (!_carteiraSilent && location.pathname !== levelUrl(st.level)) {
      // [v2.0.8] {webuiNav:'self'} — same marker as the tools pushes:
      // carteiraPop owns this state; the deep-nav handler skips it.
      try { history.pushState({ webuiNav: 'self' }, '', levelUrl(st.level) + location.search); }
      catch (err) { /* noop */ }
    }
    st.view = 'positions';
    st.txPage = 1;                     // [v1.22.3] ledger state resets
    st.txRows = null;
    st.txFilters = { ticker: '', type: '', from: '', to: '', q: '' };
    $('cart-level').innerHTML = '<span class="loading">⏳ Carregando…</span>';
    hideNote();
    loadLevel();
  }

  // [WebUI 2.0.1] back/forward between the level URLs — parses the
  // path and switches WITHOUT pushing (the _carteiraSilent flag).
  // [v2.1.13] The path now carries the VIEW segment too: a pop within
  // the SAME account (…/conta/1/proventos → …/conta/1/evolucao) only
  // switches the pane; a level change re-points the level and lands
  // on the URL's view (goto's positions-reset is overridden AFTER the
  // call — the async render reads st.view when the payload resolves).
  function carteiraPop() {
    if (!document.getElementById('carteira-root')) return;  // not on the page
    var m = location.pathname.match(/^\/webui\/carteira\/usuario\/([^/]+)$/i);
    var a = location.pathname.match(/^\/webui\/carteira\/conta\/([^/]+)(?:\/([a-z]+))?$/i);
    var kind = m ? 'user' : a ? 'account' : 'users';
    var id = m ? m[1] : a ? a[1] : null;
    var vid = (a && a[2] && CART_VIEW_IDS[a[2]]) || 'positions';
    var sameLevel = st.level.kind === kind &&
      (kind === 'users' || String(st.level.id) === String(id));
    if (sameLevel) {
      if (st.view !== vid) switchView(vid);
      return;
    }
    _carteiraSilent = true;
    try {
      goto(kind, id);
      if (kind === 'account' && vid !== 'positions') st.view = vid;
    } finally { _carteiraSilent = false; }
  }
  // The listener is registered ONCE per process; the HANDLER is always the
  // CURRENT boot's closure (a no-reload re-entry re-boots initCarteiraPage
  // with a fresh st — the old closure's st must never answer a popstate).
  window._carteiraPopHandler = carteiraPop;
  if (!window._carteiraPopBooted) {
    window._carteiraPopBooted = true;
    window.addEventListener('popstate', function() {
      if (window._carteiraPopHandler) window._carteiraPopHandler();
    });
  }

  function reconcileLevel() {
    if (st.level.kind === 'users') return;
    var alive = st.level.kind === 'user'
      ? st.users.some(function(u) { return u.id === st.level.id; })
      : st.accounts.some(function(a) { return a.id === st.level.id; });
    if (!alive) {                    // deleted entity — back to L0, re-render
      st.level = { kind: 'users' };
      loadLevel();
    }
  }

  function scopeStr() {
    return st.level.kind === 'account' ? 'account:' + st.level.id
         : st.level.kind === 'user' ? 'user:' + st.level.id : 'all';
  }

  function userById(id) {
    return st.users.filter(function(u) { return u.id === id; })[0] || null;
  }

  function stAccount(id) {
    return st.accounts.filter(function(a) { return a.id === id; })[0] || null;
  }

  function dirUser(id) {
    return ((st.dir && st.dir.users) || [])
      .filter(function(u) { return u.id === id; })[0] || null;
  }

  // ── data loads ─────────────────────────────────────────────────────────
  function loadState() {
    return api('GET', '/state').then(function(res) {
      if (!res.ok || !res.j || res.j._error) return;
      st.users = res.j.users || [];
      st.accounts = res.j.accounts || [];
      st.watchlist = res.j.watchlist || [];
      st.tickers = res.j.tickers || [];
      st.storeError = res.j.store_error || null;   // [v1.22]
      reconcileLevel();
      renderActions();
      renderCrumbs();
      if ($('cart-manage-modal').open) renderManage();
      // [v1.22] The store banner must show even if the level payload
      // rendered first — showNote is idempotent per current state.
      showNote(st.level.kind === 'account' ? (st.pos || {}) : (st.dir || {}));
    });
  }

  function loadDirectory() {
    return api('GET', '/directory').then(function(res) {
      st.dir = res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' };
      renderLevel();
    }).catch(function(err) {
      st.dir = { _error: 'Erro: ' + err.message };
      renderLevel();
    });
  }

  function loadPositions() {
    return api('GET', '/positions?scope=' + encodeURIComponent(scopeStr()))
      .then(function(res) {
        st.pos = res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' };
        renderLevel();
      })
      .catch(function(err) {
        st.pos = { _error: 'Erro: ' + err.message };
        renderLevel();
      });
  }

  function loadLevel() {
    if (st.level.kind === 'account') loadPositions();
    else loadDirectory();
  }

  function reload() { st.sustMemo = null; loadState(); loadLevel(); }

  // ── notes ──────────────────────────────────────────────────────────────
  // [v1.22] Three layers: the degraded-store banner (sticky — it is a
  // MODE, cleared only by a healthy /state), post-mutation warnings
  // (time-boxed ~15s — they must survive the reload race) and the
  // quotes note. hideNote() keeps the store banner visible.
  function hideNote() {
    var n = $('cart-note');
    if (!n) return;
    if (st.storeError) {
      n.hidden = false;
      n.innerHTML = '🚨 ' + esc(st.storeError);
      return;
    }
    n.hidden = true;
    n.textContent = '';
  }

  function showNote(d) {
    var n = $('cart-note');
    if (!n) return;
    var bits = [];
    if (st.storeError) bits.push('🚨 ' + esc(st.storeError));
    if (st.pendingNote && Date.now() < st.pendingNote.until) {
      bits.push('⚠️ ' + esc(st.pendingNote.text));
    }
    if (d && d.quotes_note) bits.push(esc(d.quotes_note));
    if (bits.length) {
      n.hidden = false;
      n.innerHTML = bits.join('<br>');
    } else {
      hideNote();
    }
  }

  // ── header actions (contextual: one create per level) ─────────────────
  function renderActions() {
    var box = $('cart-actions');
    if (!box) return;
    var html = '';
    if (st.level.kind !== 'users') {
      html += '<button class="cart-btn" data-nav="users" ' +
              'title="Voltar para os usuários">👤 Usuários</button>';
    }
    if (st.level.kind === 'user') {
      html += '<button class="cart-btn" data-act="account" ' +
              'title="Nova conta para este usuário">🏦 Nova conta</button>';
    }
    // [v2.0.14] The account level's ➕ Transação / 📥 Importar nota /
    // 📊 Importar planilha moved OUT of the header (the user's ask:
    // "many of the buttons on top are duplicated ... organize better")
    // — they live ONLY in the view bar now, beside the pills they act
    // on. The header keeps navigation + global ops; the user/users
    // levels keep the import twin here (no view bar there, and the
    // modal picks the destination account itself).
    if (st.level.kind === 'user' || st.level.kind === 'users') {
      // [v2.0.11 fix 1] available everywhere — the modal picks the
      // destination account itself.
      html += '<button class="cart-btn" data-act="import-sheet" ' +
              'title="Importar planilha CSV/XLSX de transações — escolhe a conta de destino">📊 Importar planilha</button>';
    }
    if (st.level.kind === 'users') {
      html += '<button class="cart-btn primary" data-act="user" ' +
              'title="Criar um usuário">➕ Novo usuário</button>';
    }
    html += '<button class="cart-btn" data-act="manage" ' +
            'title="⭐ Observados e 📇 cadastro de tickers">⚙️ Gerenciar</button>';
    html += '<button class="cart-btn ghost" data-act="reload" ' +
            'aria-label="Recarregar" title="Recarregar dados">🔄</button>';
    box.innerHTML = html;
  }

  // ── breadcrumb ─────────────────────────────────────────────────────────
  function renderCrumbs() {
    var box = $('cart-crumbs');
    if (!box) return;
    var html = '<span class="cart-crumb' +
      (st.level.kind === 'users' ? ' is-here' : '') + '" data-nav="users">👥 Usuários</span>';
    if (st.level.kind === 'user') {
      var u = userById(st.level.id);
      html += '<span class="cart-crumb-sep">›</span>' +
        '<span class="cart-crumb is-here" title="' + esc(u ? u.name : '') + '">👤 ' +
        esc(u ? u.name : '—') + '</span>';
    } else if (st.level.kind === 'account') {
      var a = stAccount(st.level.id);
      var au = a ? userById(a.user_id) : null;
      if (au) {
        html += '<span class="cart-crumb-sep">›</span>' +
          '<span class="cart-crumb" data-nav="user" data-id="' + esc(au.id) + '">👤 ' +
          esc(au.name) + '</span>';
      }
      html += '<span class="cart-crumb-sep">›</span>' +
        '<span class="cart-crumb is-here" title="' +
        esc((a && a.broker) || '') + '">🏦 ' + esc(a ? a.name : '—') + '</span>';
    }
    box.innerHTML = html;
    box.style.display = st.level.kind === 'users' ? 'none' : '';
  }

  // ── level dispatch ─────────────────────────────────────────────────────
  function renderLevel() {
    renderActions();
    renderCrumbs();
    if (st.level.kind === 'users') renderUsersPage();
    else if (st.level.kind === 'user') renderUserPage();
    else renderAccountPage();
  }

  // [v2.1.13] switchView — the ONE view-switch path (the click pill and
  // carteiraPop both land here): sets st.view, lights the pill, un-hides
  // the pane and runs the lazy loaders. [v2.0.10] FIX heritage (the
  // user's "Carteira and Agenda dont display anything"): the map lists
  // EVERY view container — an unlisted pane stayed hidden forever.
  function switchView(v) {
    if (!CART_VIEW_SLUGS[v]) v = 'positions';
    st.view = v;
    root.querySelectorAll('.cart-pill').forEach(function(p) {
      p.classList.toggle('is-active', p.getAttribute('data-view') === v);
    });
    var views = { positions: 'cart-positions', txs: 'cart-txs',
                  proventos: 'cart-proventos', perf: 'cart-perf',
                  alloc: 'cart-alloc',
                  caixa: 'cart-caixa', agenda: 'cart-agenda',
                  events: 'cart-events' };
    Object.keys(views).forEach(function(k) {
      var node = $(views[k]);
      if (node) node.hidden = k !== v;
    });
    // [v1.22.4] the notas registry rides the Transações view.
    var notas = $('cart-notas');
    if (notas) notas.hidden = v !== 'txs';
    if (v === 'txs' && st.txRows === null) loadTxs();
    if (v === 'txs') loadNotas();
    if (v === 'caixa') loadCaixa();
    if (v === 'proventos') loadProventos();
    if (v === 'agenda') loadAgenda();
    if (v === 'events') loadEvents();
    if (v === 'perf') loadPerf();
    if (v === 'alloc') loadAlloc();
  }

  // ── 👥 L0: the users landing (cards with their accounts' totals) ───────
  function renderUsersPage() {
    var box = $('cart-level');
    var d = st.dir || {};
    if (d._error) {
      box.innerHTML = '<div class="error">' + esc(d._error) + '</div>';
      return;
    }
    showNote(d);
    if (d.empty === 'no_users' || !(d.users || []).length) {
      hideNote();
      box.innerHTML = emptyGuide('no_users');
      return;
    }
    box.innerHTML = '<div class="cart-ucard-grid">' +
      d.users.map(userCard).join('') + '</div>';
  }

  function statCell(label, val, tooltip) {
    var v = (val === null || val === undefined || val === '')
      ? '<span class="muted">—</span>' : valNumHtml(val);
    return '<div class="cart-stat"' + (tooltip ? ' title="' + esc(tooltip) + '"' : '') + '>' +
      '<span class="cart-stat-l">' + esc(label) + '</span>' +
      '<span class="cart-stat-v">' + v + '</span></div>';
  }

  function userCard(u) {
    return '<div class="cart-ucard" data-user="' + esc(u.id) + '" role="button" tabindex="0">' +
      '<div class="cart-ucard-head">' +
        '<span class="cart-ucard-name" title="' + esc(u.name) + '">👤 ' + esc(u.name) + '</span>' +
        '<span class="cart-actions">' +
          '<button class="cart-icon-btn" data-eu="' + esc(u.id) + '" title="✏️ Editar usuário">✏️</button>' +
          '<button class="cart-icon-btn" data-du="' + esc(u.id) +
            '" title="🗑️ Excluir usuário (contas e transações junto)">🗑️</button>' +
        '</span></div>' +
      '<div class="cart-ucard-stats">' +
        statCell('Patrimônio', u.value, 'Soma das contas deste usuário ao último pregão com cotação') +
        statCell('Lucro não realizado', u.profit, 'Patrimônio − custo das posições abertas') +
        statCell('Lucro %', u.profit_pct, 'Lucro sobre o custo (PM)') +
      '</div>' +
      '<div class="cart-ucard-meta">🏦 ' + esc(String(u.account_count)) + ' conta(s) · 📋 ' +
        esc(String(u.asset_count)) + ' ativo(s) · 🧾 ' + esc(String(u.tx_count)) +
        ' transação(ões) · 💰 custo ' + esc(u.cost || '—') + '</div>' +
      '<div class="cart-ucard-open">Abrir contas →</div>' +
      '</div>';
  }

  // ── 👤 L1: inside a user (KPIs + SUBTABS: 🏦 Contas · 🧾 IR) ────────────
  // [v2.1.7] THE SUBTABS (the user's ask: "IR, i think we should add a
  // subtab for IR instead of that collapsive table, that will open the
  // possibility to add other subtabs and split IR if it gets bigger with
  // more functions"): the v1.22.2 <details> collapsible is retired —
  // the user level wears the same subtab bar pattern the app's other
  // levels speak (🇧🇷 Portuguese labels, the .subtab-nav button styles).
  // The tab rides st.userTab (survives re-renders and account switches;
  // the URL keeps the level — the tab is a view choice, not a place).
  function renderUserPage() {
    var box = $('cart-level');
    var d = st.dir || {};
    if (d._error) {
      box.innerHTML = '<div class="error">' + esc(d._error) + '</div>';
      return;
    }
    var u = dirUser(st.level.id);
    if (!u) {                                   // deleted — back to L0
      st.level = { kind: 'users' };
      loadDirectory();
      return;
    }
    showNote(d);
    var kpis = [
      { label: 'Patrimônio', value: u.value,
        tooltip: 'Soma das contas deste usuário ao último pregão com cotação' },
      { label: 'Custo (PM)', value: u.cost,
        tooltip: 'Total original — quantidade × preço médio (taxas incluídas)' },
      { label: 'Lucro não realizado', value: u.profit,
        tooltip: 'Patrimônio − custo das posições abertas' },
      { label: 'Lucro %', value: u.profit_pct,
        tooltip: 'Lucro não realizado sobre o custo' },
      { label: 'Lucro realizado', value: u.realized,
        tooltip: 'Vendas já efetuadas: (preço de venda − PM) × quantidade − taxas' },
    ];
    var html = '<div class="cart-kpis">' + valKpisHtml(kpis) + '</div>';
    // the subtab bar — Contas (the default) · IR (the v1.22.2
    // collapsible's own content, lazily fetched on first open exactly
    // as the <details> did — the walk replays the user's whole history).
    var tab = st.userTab || 'accounts';
    var tabs = [
      { key: 'accounts', label: '🏦 Contas',
        title: 'As contas do usuário — posições e transações por conta' },
      { key: 'ir', label: '🧾 IR',
        title: 'Imposto de renda mês a mês (swing × day trade, estimativa) — DARFs, pagamentos e a memória de cálculo' }
    ];
    html += '<div class="subtab-nav" role="tablist">' + tabs.map(function(t) {
      return '<button type="button" role="tab" class="subtab-btn' +
        (t.key === tab ? ' active' : '') +
        '" data-usertab="' + esc(t.key) + '" aria-selected="' +
        (t.key === tab) + '" title="' + esc(t.title) + '">' +
        esc(t.label) + '</button>';
    }).join('') + '</div>';
    if (tab === 'ir') {
      // the IR pane — the same #cart-ir-body contract loadIR/renderIR
      // own (the year selector, the month table, the DARF lifecycle,
      // the 💳 payments dialog, the 🔍 vendas drill-down).
      html += '<div class="cart-ir cart-ir-subtab">' +
        '<div id="cart-ir-body"><span class="loading">⏳ Carregando…</span></div></div>';
    } else {
      html += '<div class="cart-sec-head"><h3>🏦 Contas de ' + esc(u.name) + '</h3>' +
        '<button class="cart-btn primary" data-act="account">➕ Nova conta</button></div>';
      if (!(u.accounts || []).length) {
        html += emptyGuide('no_accounts');
      } else {
        html += '<div class="cart-ucard-grid">' + u.accounts.map(accountCard).join('') + '</div>';
      }
    }
    box.innerHTML = html;
    if (tab === 'ir') loadIR();
  }

  function loadIR() {
    var box = $('cart-ir-body');
    if (!box) return;
    // [v2.0.19] The year filter rides the request (the Tudo/ano
    // selector; st.irYear persists across opens).
    var year = st.irYear || '';
    // [v2.1.8] openai 1.7 — THE STALE-RESPONSE GUARD: the request
    // carries its generation + the scope/year it was fired for; a
    // response that lands after a user/scope/year switch (the
    // out-of-order loser of the race) renders NOTHING — the old code
    // let a slow FIRST user's IR overwrite the SECOND user's pane
    // (the backend isolation was sound; the frontend rendered the
    // wrong payload).
    var gen = (st.irGen = (st.irGen || 0) + 1);
    var wantScope = scopeStr();
    var wantYear = st.irYear || '';
    api('GET', '/ir?scope=' + encodeURIComponent(scopeStr()) +
        (year ? '&year=' + encodeURIComponent(year) : ''))
      .then(function(res) {
        if (gen !== st.irGen || scopeStr() !== wantScope ||
            (st.irYear || '') !== wantYear) return;
        if (res.ok && res.j && !res.j._error) renderIR(res.j);
        else box.innerHTML = '<div class="error">' +
          esc((res.j && res.j._error) || 'Erro ao carregar o IR.') + '</div>';
      }).catch(function(err) {
        if (gen !== st.irGen) return;
        box.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
      });
  }

  function renderIR(j) {
    var box = $('cart-ir-body');
    if (!box) return;
    // [v2.1.4] the 💳 dialog reads the month rows from the last payload
    // (no refetch to open the payment registry of a month the table
    // already carries).
    st.irData = j;
    var html = '';
    if (j.partial_account) {
      html += '<div class="cart-ir-partial">⚠️ Parcial — apenas a conta <b>' +
        esc(j.partial_account) + '</b>. O IR é por CPF: some todas as ' +
        'contas do usuário (veja o nível 👤 do usuário).</div>';
    }

    // [v2.0.19] The year selector — every distinct month-year across
    // the users (desc), "Tudo" first (the same selector pattern the 🪙
    // Proventos events table got this round).
    // [v2.0.20] openai 7 — the years come from the payload's
    // available_years (computed BEFORE the filter): the old code
    // derived them from the already-filtered months, so picking one
    // year dropped every other year from the dropdown.
    var years = (j.available_years && j.available_years.length)
      ? j.available_years.slice()
      : (function() {
          var yearSet = {};
          (j.users || []).forEach(function(u) {
            (u.months || []).forEach(function(m) {
              yearSet[m.month.slice(0, 4)] = true;
            });
          });
          return Object.keys(yearSet).sort().reverse();
        })();
    var curYear = j.year || '';
    html += '<div class="cart-ir-bar">' +
      '<label class="cart-year-picker">Ano ' +
      '<select id="ir-year-sel">' +
      '<option value="">' + (curYear ? 'Tudo' : 'Tudo ✓') + '</option>' +
      years.map(function(y) {
        return '<option value="' + valEsc(y) + '"' +
          (y === curYear ? ' selected' : '') + '>' + valEsc(y) + '</option>';
      }).join('') + '</select></label>' +
      '<button class="cart-btn" id="ir-export-btn" ' +
        'title="Exportar a tabela visível em CSV (estimativas — para conferir, não para entregar)">⬇ Exportar CSV</button>' +
      '<span class="muted">Estimativa — confira com o contador antes de pagar.</span></div>';

    var any = false;
    (j.users || []).forEach(function(u) {
      if (!u.months.length) return;
      any = true;
      html += '<h4 class="cart-ir-user">👤 ' + esc(u.user_name || '—') + '</h4>';

      // [v2.0.19] The YEAR summary (the R$ 20k/month exempt-sale
      // running total): per year — vendas swing, how much landed in
      // EXEMPT months with its result (the money the exemption kept),
      // the taxed result, IR a pagar and the DARFs still flagged.
      if ((u.years || []).length) {
        html += '<div class="cart-table-wrap"><table class="val-table cart-table cart-ir-years">' +
          '<thead><tr><th>Ano</th>' +
          '<th class="th-num" title="Total de vendas swing no ano">Vendas swing</th>' +
          '<th class="th-num" title="Vendas de AÇÕES nos meses isentos (ações ≤ R$ 20 mil) — o teto da isenção">Em meses isentos</th>' +
          '<th class="th-num" title="Resultado swing POSITIVO das AÇÕES nos meses isentos — o que a isenção poupou">Resultado isento</th>' +
          '<th class="th-num" title="Resultado swing tributável (após compensar prejuízos)">Tributável swing</th>' +
          '<th class="th-num" title="Resultado day trade tributável">Tributável day</th>' +
          '<th class="th-num" title="IR a pagar no ano (após IRRF)">IR a pagar</th>' +
          '<th class="th-num" title="IRRF estimado retido no ano">IRRF</th>' +
          '<th class="th-num" title="DARFs gerados no ano (6015/6120)">DARFs</th></tr></thead><tbody>' +
          u.years.map(function(y) {
            return '<tr><td><b>' + esc(String(y.year)) + '</b></td>' +
              '<td class="val-val">' + valNumHtml(y.swing_vol_br) + '</td>' +
              '<td class="val-val" title="' + valEsc(y.exempt_months + ' de ' + y.months + ' meses isentos') + '">' +
                valNumHtml(y.exempt_vol_br) + ' <span class="muted">(' + y.exempt_months + '/' + y.months + ')</span></td>' +
              '<td class="val-val">' + (y.exempt_res > 0 ? signedHtml(y.exempt_res_br) : '<span class="muted">—</span>') + '</td>' +
              '<td class="val-val">' + valNumHtml(y.swing_taxable_br) + '</td>' +
              '<td class="val-val">' + valNumHtml(y.day_taxable_br) + '</td>' +
              '<td class="val-val"><b>' + (y.due_total > 0 ? valNumHtml(y.due_total_br) : '<span class="muted">—</span>') + '</b></td>' +
              '<td class="val-val">' + (y.irrf > 0 ? valNumHtml(y.irrf_br) : '<span class="muted">—</span>') + '</td>' +
              '<td class="val-val">' + (y.open_darfs || '<span class="muted">—</span>') + '</td></tr>';
          }).join('') + '</tbody></table></div>';
      }

      // [v2.0.20] The per-class summary now reads the SERVER's
      // class_years block (mistral K-S1 + K-B1 — the client used to
      // re-parse the PT-BR strings and re-sum month roundings, and the
      // unsigned positives rendered neutral): the selected year's
      // block, or "total" (the whole history) on Tudo.
      var classBlock = (u.class_years
        ? ((j.year && u.class_years[j.year]) || u.class_years.total || {})
        : {});
      var classKeys = Object.keys(classBlock);
      if (classKeys.length > 1) {
        html += '<div class="cart-table-wrap"><table class="val-table cart-table cart-ir-classes">' +
          '<thead><tr><th>Classe (visível) — ' + esc(j.year || 'todo o histórico') + '</th>' +
          '<th class="th-num">Vendas swing</th>' +
          '<th class="th-num">Result. swing</th>' +
          '<th class="th-num">Vendas day</th>' +
          '<th class="th-num">Result. day</th></tr></thead><tbody>' +
          classKeys.map(function(cls) {
            var c = classBlock[cls];
            return '<tr><td>' + esc(cls) + '</td>' +
              '<td class="val-val">' + valNumHtml(c.swing_vol_br) + '</td>' +
              '<td class="val-val">' + signedHtml(c.swing_res_br) + '</td>' +
              '<td class="val-val">' + valNumHtml(c.day_vol_br) + '</td>' +
              '<td class="val-val">' + signedHtml(c.day_res_br) + '</td></tr>';
          }).join('') + '</tbody></table></div>';
      }

      // [v2.1.1] mistral L-O3 — the strip paints the pools by VALUE, not
      // a hardcoded red: a zeroed pool reads the muted "—" (the old
      // three red zeros + "(nenhum — os pools estão zerados)"
      // contradicted themselves).
      if (u.carry_now) {
        var carryCell = function(br, raw) {
          return raw > 0.005 ? '<b class="val-neg">' + valEsc(br) + '</b>'
            : '<span class="muted">—</span>';
        };
        html += '<div class="cart-ir-carry">' +
          '<span class="cart-ir-carry-label" title="Prejuízos realizados ainda não compensados — cada pool abate só o resultado positivo da própria categoria, mês a mês">📊 Prejuízos a compensar (saldo hoje):</span> ' +
          'Swing ' + carryCell(u.carry_now.swing_br, u.carry_now.swing) + ' · ' +
          'Day ' + carryCell(u.carry_now.day_br, u.carry_now.day) + ' · ' +
          'Total ' + carryCell(u.carry_now.total_br, u.carry_now.total) +
          (u.carry_now.any ? '' : ' <span class="muted">(nenhum — os pools estão zerados)</span>') +
          '</div>';
      }

      html += '<div class="cart-table-wrap"><table class="val-table cart-table cart-ir-table">' +
        '<thead><tr><th class="val-sortable">🗓️ Mês</th>' +
        '<th class="th-num" title="Valor bruto das compras do mês (informativo)">Compras</th>' +
        '<th class="th-num" title="Vendas fora de day trade — a base da isenção de R$ 20 mil">Vendas swing</th>' +
        '<th class="th-num" title="Resultado swing: vendas − custo médio − taxas">Result. swing</th>' +
        '<th class="th-num" title="Vendas casadas no mesmo dia (compra + venda)">Vendas day</th>' +
        '<th class="th-num" title="Resultado day trade do mês">Result. day</th>' +
        '<th class="th-num" title="IRRF estimado: 0,005% das vendas swing de AÇÃO/ETF/BDR (FII isento de retenção) + 1% do resultado day">IRRF</th>' +
        '<th class="th-num" title="IR estimado a pagar (alíquota − IRRF)">IR a pagar</th>' +
        '<th title="Código DARF e vencimento (último dia útil do mês seguinte) — ✓ marca o mês como PAGO (o Painel conta a partir daqui)">DARF · venc. · pago</th>' +
        '</tr></thead><tbody>';
      // [v2.0.19] The rows arrive NEWEST-FIRST (the user's ask — the
      // ledger reads latest-month-on-top; the Mês click-sort still
      // reorders both ways).
      u.months.forEach(function(m) {
        var irrfTotal = (m.irrf_s || 0) + (m.irrf_d || 0);
        var darf = (m.darfs || []).map(function(d) {
          return d.code + ' · R$ ' + d.value_br;
        }).join('<br>') || '<span class="muted">—</span>';
        // [v2.1.1] THE "DARF LIQUIDADO" TOGGLE (the user's ask: "have on
        // carteira a way to set that those old ones were paid") — a ✓
        // button per month WITH a DARF: the immediate POST persists the
        // registry (portfolio store's ir_darfs_paid), the table re-renders
        // and the ⚠️ Painel card stops alarming on the paid months (its
        // own undo: unmark).
        var paidBtn = '';
        var manageBtn = '';
        var stLine = '';
        if ((m.darfs || []).length) {
          paidBtn = (m.darf_paid
            ? '<button class="cart-icon-btn ir-paid-btn is-on" data-ir-paid="' +
                valEsc(u.user_id + '|' + m.month) +
                '" data-ir-unpay="1" title="✓ Mês marcado como pago — clique para DESMARCAR">✓ pago</button>'
            : '<button class="cart-icon-btn ir-paid-btn" data-ir-paid="' +
                valEsc(u.user_id + '|' + m.month) +
                '" title="Marcar o mês como PAGO — o card ⚠️ DARFs do Painel sai do alerta">✓ marcar pago</button>');
          // [v2.1.4] THE FULL LIFECYCLE — the 💳 dialog (valor pago, data,
          // referência, comprovante) + the derived STATUS LADDER line
          // (aguardando · pago parcialmente · divergência · vencido · pago).
          manageBtn = ' <button class="cart-icon-btn ir-darf-manage" data-ir-manage="' +
            valEsc(u.user_id + '|' + m.month) +
            '" title="Pagamentos do DARF — valor pago, data, referência, comprovante">💳</button>';
          var ds = m.darf_status || {};
          if (ds.status === 'pago') {
            stLine = '<span class="ir-st ir-st-pago">pago ✓</span>';
          } else if (ds.status === 'parcial') {
            stLine = '<span class="ir-st ir-st-parcial" title="Pago R$ ' +
              fmtBRL(ds.paid) + ' de ' + m.due_total_br + ' — falta ' +
              fmtBRL(ds.remaining) + '">parcial: ' + fmtBRL(ds.paid) + '</span>';
          } else if (ds.status === 'divergencia') {
            stLine = '<span class="ir-st ir-st-div" title="Pago R$ ' + fmtBRL(ds.paid) +
              ' vs estimado ' + m.due_total_br + ' — diferença ' +
              fmtBRL(ds.diff) + '">divergência ' + fmtBRL(ds.diff) + '</span>';
          } else if (ds.status === 'vencido') {
            stLine = '<span class="ir-st ir-st-vencido">🚨 vencido</span>';
          } else {
            stLine = '<span class="ir-st muted">aguardando</span>';
          }
        }
        // [v2.0.19] The DARF-attention flag: 🚨 overdue (vencimento
        // passed — CONFIRA se já pagou; the app has no DARF receipt),
        // ⏰ inside 10 days.
        // [v2.1.1] a PAID month wears the ✓ instead of the alarm — the
        // registry knows the payment, the flag is quiet.
        var att = '';
        if (m.darf_paid) {
          att = ' ' + flagHtml('✓',
            'Mês marcado como pago no registro do app (o recibo fica com você).');
        } else if (m.darf_attention === 'overdue') {
          att = ' ' + flagHtml('🚨', 'Vencimento já passou — confira se o DARF foi pago; o app não acompanha recibo.');
        } else if (m.darf_attention === 'soon') {
          att = ' ' + flagHtml('⏰', 'Vence nos próximos dias — confira o código e o valor.');
        }
        // [v2.1.4] THE 🔍 VENDAS DRILL-DOWN (the roadmap's "IR memória
        // de cálculo por venda" — the user's ask this round): a month
        // with sales opens its per-sale memory below the row.
        var detailBtn = ((m.swing_vol || 0) > 0 || (m.day_vol || 0) > 0)
          ? ' <button class="cart-icon-btn ir-detail-btn" data-ir-detail="' +
            valEsc(u.user_id + '|' + m.month) +
            '" title="Memória de cálculo — cada venda do mês (ticker, classe, custo médio, taxas, resultado)">🔍 vendas</button>'
          : '';
        html += '<tr' + (m.darf_paid ? ' class="ir-paid-row"' : '') + '>' +
          '<td data-sort-value="' + valEsc(m.month) + '"><b>' + esc(m.month_br) + '</b>' +
            (m.in_progress ? ' ' + flagHtml('⏳', 'Mês em andamento — os números ainda mudam') : '') +
            att + detailBtn + '</td>' +
          '<td class="val-val">' + valNumHtml(m.buy_vol_br) + '</td>' +
          '<td class="val-val">' + valNumHtml(m.swing_vol_br) +
            (m.exempt && m.acao_vol > 0
              ? ' ' + flagHtml('🛡️', 'Vendas swing de AÇÕES até R$ 20 mil ('
                + (m.acao_vol_br || 'R$ 0,00') + ') — isentas (Lei '
                + '11.033); FII/ETF/BDR seguem tributados no swing')
              : '') +
            (m.by_class && Object.keys(m.by_class).length
              ? ' <span class="muted" title="' + valEsc(Object.keys(m.by_class).map(function(cls) {
                  return cls + ': ' + m.by_class[cls].swing_res_br;
                }).join(' · ')) + '">ℹ️</span>'
              : '') + '</td>' +
          '<td class="val-val">' + signedHtml(m.swing_res_br) +
            (m.carry_used_s > 0 ? ' ' + flagHtml('↩️',
              'Compensado R$ ' + String(m.carry_used_s).replace('.', ',') +
              ' de prejuízo swing anterior') : '') + '</td>' +
          '<td class="val-val">' + valNumHtml(m.day_vol_br) + '</td>' +
          '<td class="val-val">' + signedHtml(m.day_res_br) +
            (m.carry_used_d > 0 ? ' ' + flagHtml('↩️',
              'Compensado R$ ' + String(m.carry_used_d).replace('.', ',') +
              ' de prejuízo day trade anterior') : '') + '</td>' +
          '<td class="val-val" title="Swing R$ ' + m.irrf_s_br + ' · Day R$ ' + m.irrf_d_br + '">' +
            (irrfTotal > 0 ? valNumHtml(fmtBRL(irrfTotal)) : '<span class="muted">—</span>') + '</td>' +
          '<td class="val-val"><b>' + (m.due_total > 0
              ? valNumHtml(m.due_total_br)
              : '<span class="muted">—</span>') + '</b></td>' +
          '<td>' + darf + '<br><span class="muted">' + esc(fmtDate(m.due_date)) +
            '</span><br>' + stLine + '<br>' + paidBtn + manageBtn + '</td>' +
          '</tr>';
        // [v2.1.5] THE IN-PROGRESS "PREVISÃO" SUB-LINE — one muted line
        // under the month's main cells (the ir-detail-row's own pattern,
        // the DARF ladder's own voice): the running exemption margin
        // ("how much MORE in AÇÃO swing sales fits under the R$ 20 mil
        // ceiling before the month's stock gains lose the exemption —
        // or the honest 'lost it' when the sales already passed 20k"),
        // the sub-R$ 10 no-DARF accumulation, the IRRF credit the next
        // month's DARF discounts and the prior month's rest this DARF
        // carries. Compact by design: one line, several facts, only the
        // bits the row actually carries. (The IR payload's *_br values
        // ride BARE — "7.600,00" — so the prose lines say "R$" aloud.)
        var ipBits = [];
        if (m.in_progress) {
          if (m.exempt === false) {
            ipBits.push('🛡️ Isenção perdida (vendas de ações > R$ 20 mil no mês)');
          } else if (m.exempt_margin_br) {
            ipBits.push('🛡️ Isenção: margem de R$ ' + esc(m.exempt_margin_br) +
              ' em vendas de ações até o fim do mês');
          }
        }
        if (m.irrf_credit_br) {
          ipBits.push('↩️ IRRF a compensar: R$ ' + esc(m.irrf_credit_br) +
            ' (abate o DARF do mês seguinte)');
        }
        if (m.defer_in_br) {
          ipBits.push('📦 Este DARF carrega R$ ' + esc(m.defer_in_br) +
            ' acumulado(s) do mês anterior');
        }
        if (m.no_darf_note) ipBits.push('ℹ️ ' + esc(m.no_darf_note));
        if (ipBits.length) {
          html += '<tr class="ir-subnote-row" data-subnote-for="' +
            valEsc(m.month) + '"><td colspan="9" data-sort-value="' +
            valEsc(m.month) + '">' +
            '<div class="ir-inprogress-note">' +
            ipBits.join(' · ') +
            '</div></td></tr>';
        }
      });
      html += '</tbody></table></div>';
      if (u.months.some(function(m) { return m.carry_s_after > 0 || m.carry_d_after > 0; })) {
        var last = u.months[u.months.length - 1];
        html += '<p class="cart-note-line">↩️ Prejuízo a compensar (acumulado até ' +
          esc(last.month_br) + '): swing ' + valNumHtml(last.carry_s_after_br) +
          ' · day trade ' + valNumHtml(last.carry_d_after_br) + '.</p>';
      }
    });
    if (!any) {
      html += '<div class="cart-empty"><h3>Nada por aqui ainda</h3>' +
        '<p>O IR mês a mês aparece quando houver transações — vendas ' +
        'swing (com isenção até R$ 20 mil) e day trade (20%).</p></div>';
    }
    html += '<ul class="cart-ir-notes">' + (j.notes || []).map(function(n) {
      return '<li>' + esc(n) + '</li>';
    }).join('') + '</ul>';
    box.innerHTML = html;

    // [v2.0.19] the selector + the CSV export wiring
    var yearSel = $('ir-year-sel');
    if (yearSel) yearSel.addEventListener('change', function() {
      st.irYear = yearSel.value || '';
      loadIR();
    });
    var expBtn = $('ir-export-btn');
    if (expBtn) expBtn.addEventListener('click', function() { exportIRCsv(j); });

    // [v2.1.1] the "DARF liquidado" toggles — one delegated listener on
    // the table (the buttons re-render per change): the immediate POST
    // writes the registry, then loadIR() re-reads (the ✓, the row tint
    // and the ⚠️ Painel card all read the same registry — the Painel
    // refetches on its own TTL/refresh).
    var irBody = $('cart-ir-body');
    if (irBody) {
      // [v2.1.4] THE 🔍 VENDAS DRILL-DOWN — one delegated listener: the
      // first click fetches the month's per-sale memory (GET /ir/detail)
      // and inserts the detail row under the month; a second click on
      // the same button collapses it (its own undo).
      irBody.addEventListener('click', function(e) {
        var btn = e.target && e.target.closest
          ? e.target.closest('[data-ir-detail]') : null;
        if (!btn) return;
        e.preventDefault();
        e.stopPropagation();
        var parts = String(btn.getAttribute('data-ir-detail') || '').split('|');
        var userId = parts.shift() || '';
        var month = parts.join('|');
        var tr = btn.closest('tr');
        if (!tr || !month) return;
        var open = tr.parentNode.querySelector(
          'tr.ir-detail-row[data-detail-for="' + userId + '||' + month + '"]');
        if (open) { open.remove(); return; }
        btn.disabled = true;
        api('GET', '/ir/detail?scope=' + encodeURIComponent(scopeStr()) +
            '&month=' + encodeURIComponent(month))
          .then(function(res) {
            btn.disabled = false;
            if (res.ok && res.j && res.j.ok) {
              renderIrDetailRow(tr, res.j, userId, month);
            } else {
              var em = (res.j && res.j._error) || 'Erro ao carregar as vendas.';
              btn.insertAdjacentHTML('afterend',
                ' <span class="cart-err-msg">' + esc(em) + '</span>');
            }
          })
          .catch(function(err) {
            btn.disabled = false;
            btn.insertAdjacentHTML('afterend',
              ' <span class="cart-err-msg">Erro: ' + esc(err.message) + '</span>');
          });
      });
      // [v2.1.4] THE 💳 DIALOG OPENER — the payment registry manager
      // (valor pago, data, referência, comprovante, the status ladder).
      irBody.addEventListener('click', function(e) {
        var btn = e.target && e.target.closest
          ? e.target.closest('[data-ir-manage]') : null;
        if (!btn) return;
        e.preventDefault();
        e.stopPropagation();
        var parts = String(btn.getAttribute('data-ir-manage') || '').split('|');
        var userId = parts.shift() || '';
        var month = parts.join('|');
        if (userId && month) openIrDarfDialog(userId, month);
      });
      irBody.addEventListener('click', function(e) {
        var btn = e.target && e.target.closest
          ? e.target.closest('[data-ir-paid]') : null;
        if (!btn) return;
        var parts = String(btn.getAttribute('data-ir-paid') || '').split('|');
        var user = parts.shift() || '';
        var month = parts.join('|');
        var unpay = btn.hasAttribute('data-ir-unpay');
        btn.disabled = true;
        api('POST', '/ir/darf_paid', { user: user, month: month,
                                        paid: !unpay })
          .then(function(res) {
            btn.disabled = false;
            if (res.ok && res.j && res.j.ok) {
              loadIR();
              // the Painel's ⚠️ card reads the same registry — bust the
              // memo so the next open is honest.
              _homeReq = null;
              loadHomeData();
            } else {
              var em = (res.j && (res.j._error ||
                      (res.j.errors && res.j.errors._error))) || 'Erro.';
              btn.insertAdjacentHTML('afterend',
                ' <span class="cart-err-msg">' + esc(em) + '</span>');
            }
          })
          .catch(function(err) {
            btn.disabled = false;
            btn.insertAdjacentHTML('afterend',
              ' <span class="cart-err-msg">Erro: ' + esc(err.message) + '</span>');
          });
      });
    }
  }

  // [v2.0.19] The year-end CSV export (the roadmap item): the VISIBLE
  // users/months exactly as the table shows them, semicolon-separated,
  // pt-BR numbers untouched, BOM for Excel.
  function exportIRCsv(j) {
    var lines = [];
    (j.users || []).forEach(function(u) {
      lines.push([]);
      lines.push([u.user_name || '—']);
      lines.push(['Mês', 'Compras', 'Vendas swing', 'Result. swing',
                  'Vendas day', 'Result. day', 'IRRF', 'IR a pagar',
                  'DARF', 'Vencimento', 'Situação', 'DARF pago']);
      (u.months || []).forEach(function(m) {
        var darfs = (m.darfs || []).map(function(d) { return d.code; }).join('/');
        lines.push([
          m.month_br, m.buy_vol_br, m.swing_vol_br, m.swing_res_br,
          m.day_vol_br, m.day_res_br,
          (m.irrf_s || 0) + (m.irrf_d || 0) ? fmtBRL((m.irrf_s || 0) + (m.irrf_d || 0)) : '',
          m.due_total > 0 ? m.due_total_br : '',
          darfs, fmtDate(m.due_date),
          m.darf_paid ? 'pago ✓'
            : m.in_progress ? 'mês em andamento'
            : (m.darf_attention === 'overdue' ? 'vencido — conferir'
               : m.darf_attention === 'soon' ? 'vence em breve' : ''),
          m.darf_paid ? 'sim' : ''
        ]);
      });
    });
    var csv = '\ufeff' + lines.map(function(row) {
      return row.map(function(cell) {
        return '"' + String(cell == null ? '' : cell).replace(/"/g, '""') + '"';
      }).join(';');
    }).join('\r\n');
    var blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'ir_estimativa_' + (j.year || 'tudo') + '_' +
      new Date().toISOString().slice(0, 10) + '.csv';
    document.body.appendChild(a);
    a.click();
    setTimeout(function() {
      URL.revokeObjectURL(a.href);
      a.remove();
    }, 0);
  }

  // [v2.1.4] THE IR MEMÓRIA DE CÁLCULO ROW — the drill-down the 🔍
  // vendas button opens: EVERY sale leg of the month (ticker, classe,
  // day/swing, qtd, custo médio, valor, taxas, resultado, IRRF
  // estimado, o que alimenta o pool de prejuízo), plus the month's own
  // aggregate strip (to reconcile the sum against the table row) and
  // the ⬇ CSV export — "reconcile the estimate against the broker
  // notes" (the roadmap item's own words).
  function renderIrDetailRow(tr, j, userId, month) {
    var users = (j.users || []).filter(function(u) {
      return String(u.user_id) === String(userId);
    });
    var u = users[0] || null;
    if (!u) {
      tr.insertAdjacentHTML('afterend',
        '<tr class="ir-detail-row"><td colspan="9"><span class="muted">' +
        'Sem vendas para este usuário no mês.</span></td></tr>');
      return;
    }
    var mr = u.month_row || {};
    var agg = '<div class="ir-detail-aggr">' +
      '<b>' + esc(j.month_br || month) + ' — ' + esc(u.user_name || '—') +
      '</b>: vendas swing ' + valNumHtml(mr.swing_vol_br || 'R$ 0,00') +
      ' (resultado ' + signedHtml(mr.swing_res_br || 'R$ 0,00') + ')' +
      ' · vendas day ' + valNumHtml(mr.day_vol_br || 'R$ 0,00') +
      ' (resultado ' + signedHtml(mr.day_res_br || 'R$ 0,00') + ')' +
      ' · IRRF ' + valNumHtml(mr.irrf_s_br || 'R$ 0,00') +
      (mr.irrf_d > 0.005 ? ' + ' + valNumHtml(mr.irrf_d_br) : '') +
      ' · <b>IR a pagar ' + (mr.due_total > 0
        ? valNumHtml(mr.due_total_br) : '<span class="muted">R$ 0,00</span>') +
      '</b></div>';
    var h = '<tr class="ir-detail-row" data-detail-for="' +
      valEsc(String(userId)) + '||' + valEsc(month) + '">' +
      '<td colspan="9"><div class="ir-detail-box">' + agg;
    if ((u.sales || []).length) {
      h += '<div class="cart-table-wrap"><table class="val-table cart-table ir-detail-table">' +
        '<thead><tr><th>#</th><th>Data</th><th>Ticker</th>' +
        '<th title="Classe do ativo (código BDI do cotahist)">Classe</th>' +
        '<th title="Day trade = a perna casada no mesmo dia; Swing = a venda fora do casamento">Tipo</th>' +
        '<th class="th-num">Qtd</th>' +
        '<th class="th-num" title="Custo médio da posição na venda (day trade: o preço médio da compra do dia)">Custo médio</th>' +
        '<th class="th-num">Valor da venda</th>' +
        '<th class="th-num">Taxas</th>' +
        '<th class="th-num">Resultado</th>' +
        '<th class="th-num" title="IRRF estimado por linha — swing 0,005% do valor (Ação/ETF/BDR) · day 1% do resultado positivo">IRRF est.</th>' +
        '<th class="th-num" title="O resultado negativo que alimenta o pool de prejuízo da categoria no mês">→ Prejuízo</th>' +
        '<th>Conta</th></tr></thead><tbody>';
      u.sales.forEach(function(s) {
        h += '<tr>' +
          '<td class="muted">' + esc(String(s.n)) + '</td>' +
          '<td>' + esc(s.date_br) + '</td>' +
          '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(s.ticker) + '">' +
            tkPillHtml(s.ticker) + '</a></td>' +
          '<td>' + esc(s.class) + '</td>' +
          '<td>' + (s.kind === 'Day trade'
            ? '<span class="cart-flag" title="Perna casada no mesmo dia">⚡ ' + esc(s.kind) + '</span>'
            : esc(s.kind)) +
            (s.uncovered_br
              ? ' <span class="cart-flag" title="Venda além da posição coberta: ' + esc(s.uncovered_br) +
                ' a descoberto (o resultado realizado é só a parte coberta)">🚨</span>'
              : '') + '</td>' +
          '<td class="val-val">' + esc(s.qty_br) + '</td>' +
          '<td class="val-val">' + valNumHtml(s.avg_cost_br) + '</td>' +
          '<td class="val-val">' + valNumHtml(s.proceeds_br) + '</td>' +
          '<td class="val-val">' + valNumHtml(s.fees_br) + '</td>' +
          '<td class="val-val">' + signedHtml(s.realized_br) + '</td>' +
          '<td class="val-val">' + (s.irrf_br === '—'
            ? '<span class="muted">—</span>' : valNumHtml(s.irrf_br)) + '</td>' +
          '<td class="val-val">' + (s.carry_br === '—'
            ? '<span class="muted">—</span>'
            : '<b class="val-neg">' + esc(s.carry_br) + '</b>') + '</td>' +
          '<td class="cart-name" title="' + valEsc(s.account) + '">' + esc(s.account) + '</td>' +
          '</tr>';
      });
      h += '</tbody></table></div>' +
        '<div class="ir-detail-actions">' +
        '<button class="cart-btn" data-ir-detail-csv="' +
        valEsc(String(userId)) + '||' + valEsc(month) +
        '">⬇ Exportar CSV</button>' +
        '<span class="muted">' + (j.notes || [])[1] + '</span></div>';
    } else {
      h += '<div class="cart-empty" style="padding:12px"><p>Nenhuma venda neste mês — só compras (ou nada).</p></div>';
    }
    h += '</div></td></tr>';
    tr.insertAdjacentHTML('afterend', h);
    var box = tr.parentNode.querySelector(
      'tr.ir-detail-row[data-detail-for="' + userId + '||' + month + '"]');
    if (box) {
      var csvBtn = box.querySelector('[data-ir-detail-csv]');
      if (csvBtn) csvBtn.addEventListener('click', function() {
        exportIrDetailCsv(j, u, month);
      });
    }
  }

  // [v2.1.4] The per-sale CSV — the drill-down's own export (the same
  // semicolon + BOM recipe the year export rides).
  function exportIrDetailCsv(j, u, month) {
    var lines = [['Usuário', 'Mês', 'Data', 'Ticker', 'Classe', 'Tipo',
                  'Qtd', 'Custo médio', 'Preço médio', 'Valor da venda',
                  'Taxas', 'Resultado', 'IRRF estimado',
                  'Alimenta prejuízo', 'Conta']];
    (u.sales || []).forEach(function(s) {
      lines.push([u.user_name || '—', j.month_br || month, s.date_br,
                  s.ticker, s.class, s.kind, s.qty_br, s.avg_cost_br,
                  s.avg_price_br, s.proceeds_br, s.fees_br, s.realized_br,
                  s.irrf_br || '', s.carry_br === '—' ? '' : s.carry_br,
                  s.account]);
    });
    var csv = '\ufeff' + lines.map(function(row) {
      return row.map(function(cell) {
        return '"' + String(cell == null ? '' : cell).replace(/"/g, '""') + '"';
      }).join(';');
    }).join('\r\n');
    var blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'ir_memoria_' + month + '_' +
      (u.user_name || 'usuario').replace(/[^A-Za-z0-9]+/g, '_') + '.csv';
    document.body.appendChild(a);
    a.click();
    setTimeout(function() {
      URL.revokeObjectURL(a.href);
      a.remove();
    }, 0);
  }

  // [v2.1.4] THE 💳 DARF PAYMENT DIALOG — the full lifecycle's
  // manager: the month's estimate + the derived status + every recorded
  // payment (remove one by one, receipts linked) + the add-payment form
  // (valor pago, data, referência, comprovante — the file rides base64).
  // The status itself is DERIVED server-side (ir_helper.darf_month_status
  // — the ladder: aguardando · pago parcialmente · divergência · vencido
  // · pago); this dialog only writes the facts.
  function openIrDarfDialog(userId, month) {
    var dlg = $('ir-darf-modal');
    if (!dlg) return;
    st.irDarfCtx = { user: userId, month: month };
    if (!openIrDarfDialogRefresh(userId, month)) return;
    if (!dlg.open) dlg.showModal();
  }

  function renderIrDarfPayments(m) {
    var box = $('ir-darf-payments');
    if (!box) return;
    var pays = m && m.darf_payments ? m.darf_payments : [];
    if (!pays.length) {
      box.innerHTML = '<p class="muted">Nenhum pagamento registrado — o mês ' +
        'considera-se aguardando (ou vencido, se o vencimento passou).</p>';
      return;
    }
    box.innerHTML = '<h4>Pagamentos registrados</h4>' + pays.map(function(p) {
      var amt = (p.amount != null && p.amount_br)
        ? valNumHtml(p.amount_br) : '<span class="muted">valor estimado</span>';
      var rc = '';
      if (p.receipt && p.receipt.file) {
        rc = ' <a class="cart-link" target="_blank" rel="noopener" href="/api/webui/portfolio/ir/receipt?user=' +
          encodeURIComponent(st.irDarfCtx.user) + '&month=' +
          encodeURIComponent(st.irDarfCtx.month) + '&file=' +
          encodeURIComponent(p.receipt.file) + '">📎 ' +
          esc(p.receipt.label || 'comprovante') + '</a>';
      }
      return '<div class="ir-darf-pay"><span class="ir-darf-pay-date">' +
        esc(p.date_br || '—') + '</span><span class="ir-darf-pay-amt">' + amt + '</span>' +
        '<span class="ir-darf-pay-ref">' + esc(p.reference || '') + rc + '</span>' +
        '<button class="cart-icon-btn" data-ir-pay-del="' + valEsc(p.id) +
          '" title="Remover este registro de pagamento">🗑️</button></div>';
    }).join('');
  }

  function initIrDarfDialog() {
    var dlg = $('ir-darf-modal');
    if (!dlg || dlg._irDarfBooted) return;
    dlg._irDarfBooted = true;
    // remove a payment record
    dlg.addEventListener('click', function(e) {
      var btn = e.target && e.target.closest
        ? e.target.closest('[data-ir-pay-del]') : null;
      if (!btn) return;
      var id = btn.getAttribute('data-ir-pay-del') || '';
      var ctx = st.irDarfCtx || {};
      if (!id || !ctx.user || !ctx.month) return;
      btn.disabled = true;
      api('POST', '/ir/darf_payment', {
        user: ctx.user, month: ctx.month, action: 'remove', id: id
      }).then(function(res) {
        btn.disabled = false;
        if (res.ok && res.j && res.j.ok) {
          loadIR();
          // refresh the dialog from the reloaded payload
          setTimeout(function() {
            openIrDarfDialogRefresh(ctx.user, ctx.month);
          }, 250);
        } else {
          var em = (res.j && res.j._error) || 'Erro.';
          var msg = $('ir-darf-msg');
          if (msg) msg.textContent = em;
        }
      }).catch(function(err) {
        btn.disabled = false;
        var msg2 = $('ir-darf-msg');
        if (msg2) msg2.textContent = 'Erro: ' + err.message;
      });
    });
    // save a payment record
    var save = $('ir-darf-save');
    if (save) save.addEventListener('click', function() {
      var ctx = st.irDarfCtx || {};
      if (!ctx.user || !ctx.month) return;
      var amt = ($('ir-darf-amount') || {}).value || '';
      var dt = ($('ir-darf-date') || {}).value || '';
      var ref = ($('ir-darf-ref') || {}).value || '';
      var fl = $('ir-darf-file');
      var msg = $('ir-darf-msg');
      if (msg) msg.textContent = '';
      var go = function(b64, name) {
        api('POST', '/ir/darf_payment', {
          user: ctx.user, month: ctx.month, action: 'add',
          amount: amt || null, date: dt, reference: ref,
          receipt_b64: b64 || '', receipt_filename: name || ''
        }).then(function(res) {
          if (res.ok && res.j && res.j.ok) {
            loadIR();
            setTimeout(function() {
              openIrDarfDialogRefresh(ctx.user, ctx.month);
            }, 250);
          } else {
            var em = (res.j && res.j._error) || 'Erro.';
            if (msg) msg.textContent = em;
          }
        }).catch(function(err) {
          if (msg) msg.textContent = 'Erro: ' + err.message;
        });
      };
      if (fl && fl.files && fl.files.length) {
        var f = fl.files[0];
        if (f.size > 5 * 1024 * 1024) {
          if (msg) msg.textContent = 'Comprovante muito grande (máx 5 MB).';
          return;
        }
        var rd = new FileReader();
        rd.onload = function() {
          go(String(rd.result || '').split(',')[1] || '', f.name);
        };
        rd.onerror = function() {
          if (msg) msg.textContent = 'Não consegui ler o arquivo.';
        };
        rd.readAsDataURL(f);
      } else {
        go('', '');
      }
    });
  }

  // reopen (refresh) the dialog from the RELOADED payload — the month
  // row the table now carries (a save/remove changes the status).
  function openIrDarfDialogRefresh(userId, month) {
    var j = st.irData || {};
    var u = null;
    (j.users || []).forEach(function(x) {
      if (String(x.user_id) === String(userId)) u = x;
    });
    var m = null;
    if (u) (u.months || []).forEach(function(x) {
      if (String(x.month) === String(month)) m = x;
    });
    if (!m) return false;
    st.irDarfMonth = m;
    var mt = $('ir-darf-month');
    if (mt) mt.textContent = (m.month_br || month);
    var head = $('ir-darf-head');
    if (head) {
      var ds = m.darf_status || {};
      var dsLabel = { pago: 'pago ✓', parcial: 'pago parcialmente',
                      divergencia: 'divergência', vencido: 'vencido 🚨',
                      aguardando: 'aguardando' }[ds.status] || '—';
      head.innerHTML = '<div class="ir-darf-line"><span>Estimado</span>' +
        '<b>' + (m.due_total > 0 ? valNumHtml(m.due_total_br) : 'R$ 0,00') + '</b></div>' +
        '<div class="ir-darf-line"><span>Vencimento</span><b>' + esc(fmtDate(m.due_date)) + '</b></div>' +
        '<div class="ir-darf-line"><span>Pago</span><b>' + fmtBRL(ds.paid || 0) + '</b></div>' +
        '<div class="ir-darf-line"><span>Situação</span><b>' + esc(dsLabel) +
        (ds.status === 'parcial' ? ' — falta ' + fmtBRL(ds.remaining)
          : ds.status === 'divergencia' ? ' — diferença ' + fmtBRL(ds.diff)
          : '') + '</b></div>';
    }
    renderIrDarfPayments(m);
    ['ir-darf-amount', 'ir-darf-date', 'ir-darf-ref'].forEach(function(id) {
      var el = $(id);
      if (el) el.value = '';
    });
    var fl = $('ir-darf-file');
    if (fl) fl.value = '';
    var msg = $('ir-darf-msg');
    if (msg) msg.textContent = '';
    return true;
  }

  function accountCard(a) {
    return '<div class="cart-ucard" data-acc="' + esc(a.id) + '" role="button" tabindex="0">' +
      '<div class="cart-ucard-head">' +
        '<span class="cart-ucard-name" title="' +
          esc(a.name + (a.broker ? ' · ' + a.broker : '')) + '">🏦 ' + esc(a.name) +
          (a.watch ? ' <span class="cart-flag" title="⭐ Conta exibida no Painel">⭐</span>' : '') +
        '</span>' +
        '<span class="cart-actions">' +
          '<button class="cart-icon-btn" data-aw="' + esc(a.id) + '" ' +
            (a.watch ? 'title="⭐ Retirar conta do Painel"' : 'title="☆ Exibir conta no Painel"') + '>' +
            (a.watch ? '⭐' : '☆') + '</button>' +
          '<button class="cart-icon-btn" data-ea="' + esc(a.id) + '" title="✏️ Editar conta">✏️</button>' +
          '<button class="cart-icon-btn" data-da="' + esc(a.id) +
            '" title="🗑️ Excluir conta (transações junto)">🗑️</button>' +
        '</span></div>' +
      (a.broker ? '<div class="cart-ucard-broker">🏢 ' + esc(a.broker) + '</div>' : '') +
      '<div class="cart-ucard-stats">' +
        statCell('Patrimônio', a.value, 'Posições desta conta ao último pregão com cotação') +
        statCell('Lucro não realizado', a.profit, 'Patrimônio − custo das posições abertas') +
        statCell('Lucro %', a.profit_pct, 'Lucro sobre o custo (PM)') +
      '</div>' +
      '<div class="cart-ucard-meta">📋 ' + esc(String(a.asset_count)) + ' ativo(s) · 🧾 ' +
        esc(String(a.tx_count)) + ' transação(ões) · 💰 custo ' + esc(a.cost || '—') + '</div>' +
      '<div class="cart-ucard-open">Abrir posições →</div>' +
      '</div>';
  }

  // ── 🏦 L2: inside an account (KPIs + posições + transações) ────────────
  function renderAccountPage() {
    var box = $('cart-level');
    var d = st.pos || {};
    if (d._error) {
      box.innerHTML = '<div class="error">' + esc(d._error) + '</div>';
      return;
    }
    showNote(d);
    if (d.empty) {
      if (d.empty === 'no_txs') {
        box.innerHTML = emptyGuide('no_txs');
      } else {
        box.innerHTML = '<div class="cart-empty"><h3>💡 Conta não encontrada</h3>' +
          '<p>Esta conta não existe mais — volte aos usuários.</p>' +
          '<button class="cart-btn" data-nav="users">👤 Usuários</button></div>';
      }
      return;
    }

    var labelBits = [];
    if (d.scope_label) labelBits.push(d.scope_label);
    if (d.session_date) labelBits.push('pregão ' + d.session_date);
    var html = '<div class="cart-kpis">' + valKpisHtml(d.kpis || []) + '</div>';
    // [v1.22.3] Alertas disparados — the banner between the KPIs and
    // the view bar (loaded async; hidden when empty).
    html += '<div id="cart-alert-banner"></div>';
    // [v1.22.3] FIVE views now: Posições · Transações · Proventos ·
    // Evolução · Alocação — each lazy (loaded on first open).
    // [v2.0.9] TWO more: 💰 Caixa (aportes/retiradas CRUD + the saldo)
    // and 📅 Agenda (the upcoming ex/payment calendar).
    html += '<div class="cart-viewbar"><div class="cart-pills" role="group" aria-label="Visão">' +
      '<button class="cart-pill' + (st.view === 'positions' ? ' is-active' : '') +
        '" data-view="positions">Posições</button>' +
      '<button class="cart-pill' + (st.view === 'txs' ? ' is-active' : '') +
        '" data-view="txs">Transações</button>' +
      '<button class="cart-pill' + (st.view === 'caixa' ? ' is-active' : '') +
        '" data-view="caixa" title="Movimentações de caixa: aportes e retiradas">💰 Caixa</button>' +
      '<button class="cart-pill' + (st.view === 'proventos' ? ' is-active' : '') +
        '" data-view="proventos">🪙 Proventos</button>' +
      '<button class="cart-pill' + (st.view === 'agenda' ? ' is-active' : '') +
        '" data-view="agenda" title="Datas com e pagamentos futuros com o valor estimado">📅 Agenda</button>' +
      // [v2.1.5] 🏢 EVENTOS — the corporate-actions audit timeline, its
      // own pill right after the Agenda (the user's ask: splits/
      // grupamentos/bonificações deserve a "Central de eventos" — the
      // before/after of qty · PM · custo total, the cost-preservation
      // ✓/⚠ and the warnings, one auditable row per event).
      '<button class="cart-pill' + (st.view === 'events' ? ' is-active' : '') +
        '" data-view="events" title="Splits, grupamentos e bonificações — a auditoria do antes/depois">🏢 Eventos</button>' +
      '<button class="cart-pill' + (st.view === 'perf' ? ' is-active' : '') +
        '" data-view="perf">📈 Evolução</button>' +
      '<button class="cart-pill' + (st.view === 'alloc' ? ' is-active' : '') +
        '" data-view="alloc">🥧 Alocação</button></div>' +
      '<span class="cart-scope-label">' + esc(labelBits.join(' · ')) + '</span>' +
      '<span class="cart-toolbar-spacer"></span>' +
      '<button class="cart-btn" data-act="sim" ' +
        'title="Simular vendas/compras sem gravar nada">🧪 Simular</button>' +
      '<button class="cart-btn" data-act="fund" ' +
        'title="Registrar aporte ou retirada de caixa nesta conta">➕ Movimentação</button>' +
      '<button class="cart-btn primary" data-act="tx" ' +
        'title="Registrar transação ou evento corporativo nesta conta">➕ Transação</button>' +
      '<button class="cart-btn" data-act="import" ' +
        'title="Importar nota de corretagem (PDF) nesta conta">📥 Importar nota</button>' +
      '<button class="cart-btn" data-act="import-sheet" ' +
        'title="Importar planilha CSV/XLSX (Ticket, Data Compra, Quantidade, Valor Compra)">📊 Importar planilha</button></div>';
    html += '<div id="cart-positions" class="cart-view"' +
      (st.view === 'positions' ? '' : ' hidden') + '></div>';
    html += '<div id="cart-txs" class="cart-view"' +
      (st.view === 'txs' ? '' : ' hidden') + '></div>';
    // [v1.22.3] the lazy views — filled on demand.
    html += '<div id="cart-caixa" class="cart-view"' +
      (st.view === 'caixa' ? '' : ' hidden') + '></div>';
    html += '<div id="cart-proventos" class="cart-view"' +
      (st.view === 'proventos' ? '' : ' hidden') + '></div>';
    html += '<div id="cart-agenda" class="cart-view"' +
      (st.view === 'agenda' ? '' : ' hidden') + '></div>';
    // [v2.1.5] the 🏢 Eventos pane (the v2.0.9 lazy-view pattern).
    html += '<div id="cart-events" class="cart-view"' +
      (st.view === 'events' ? '' : ' hidden') + '></div>';
    html += '<div id="cart-perf" class="cart-view"' +
      (st.view === 'perf' ? '' : ' hidden') + '></div>';
    html += '<div id="cart-alloc" class="cart-view"' +
      (st.view === 'alloc' ? '' : ' hidden') + '></div>';
    // [v1.22.2] imported-notas registry (undo/dedup visibility).
    // [v1.22.4] It belongs to the TRANSAÇÕES view only (it used to
    // hang under every view — now it shows/hides with the pill).
    html += '<div id="cart-notas" class="cart-notas"' +
      (st.view === 'txs' ? '' : ' hidden') + '></div>';
    box.innerHTML = html;
    renderPositionsTable(d);
    // [v1.22.3] page-1 seeds the ledger; the filter bar re-fetches.
    st.txRows = d.txs || [];
    st.txTotal = d.tx_total || st.txRows.length;
    st.txPages = Math.max(1, Math.ceil(st.txTotal / 50));
    renderTxsTable();
    if (st.view === 'caixa') loadCaixa();
    if (st.view === 'proventos') loadProventos();
    if (st.view === 'agenda') loadAgenda();
    if (st.view === 'events') loadEvents();
    if (st.view === 'perf') loadPerf();
    if (st.view === 'alloc') loadAlloc();
    loadAlertBanner();
    loadNotas();
  }

  function emptyGuide(kind) {
    if (kind === 'no_users') {
      return '<div class="cart-empty"><h3>💡 Comece pela estrutura</h3>' +
        '<ol><li>Crie um <b>usuário</b> (você, cônjuge, empresa…)</li>' +
        '<li>Adicione uma <b>conta</b> por corretora</li>' +
        '<li>Registre <b>compras e vendas</b> — as posições e o preço médio ' +
        'se montam sozinhos</li></ol>' +
        '<button class="cart-btn primary" data-act="user">➕ Criar primeiro usuário</button></div>';
    }
    if (kind === 'no_accounts') {
      return '<div class="cart-empty"><h3>💡 Sem contas ainda</h3>' +
        '<p>Adicione uma conta de corretora para começar a lançar transações.</p>' +
        '<button class="cart-btn primary" data-act="account">➕ Adicionar conta</button></div>';
    }
    return '<div class="cart-empty"><h3>💡 Sem transações</h3>' +
      '<p>Registre uma compra ou venda — a posição, o preço médio e o lucro ' +
      'aparecem aqui. ✅ compra · ❌ venda · preço 0 = ⚠️ bonificação.</p>' +
      '<button class="cart-btn primary" data-act="tx">➕ Registrar transação</button> ' +
      '<button class="cart-btn" data-act="import">📥 Importar nota de corretagem</button> ' +
      '<button class="cart-btn" data-act="import-sheet" ' +
        'title="Importar planilha CSV/XLSX (Ticket, Data Compra, Quantidade, Valor Compra)">📊 Importar planilha</button></div>';
  }

  function signedHtml(s) {
    if (s === null || s === undefined) return '<span class="muted">—</span>';
    var cls = String(s).charAt(0) === '-' ? 'val-neg'
            : (String(s).charAt(0) === '+' ? 'val-pos' : 'val-zero');
    return '<span class="' + cls + '">' + esc(s) + '</span>';
  }

  function flagHtml(emoji, tip) {
    return '<span class="cart-flag" title="' + esc(tip) + '">' + emoji + '</span>';
  }

  // [v2.0.19] The yield-ladder chip (the DY 12m / YOC 12m columns): a
  // {bg, color, range} payload from the server's divyield ladder
  // renders as the pastel pill (the ins-pill pattern); no chip → the
  // plain signed value.
  // [v2.0.20] The FONT reads the BAND COLOR (the pill's own border
  // color — the user's ask: "column DY 12m has font set to black making
  // it really hard to read with dark theme, set it as same color as
  // the border of that color scheme"): the ladder's text color is the
  // Google-Sheets black-text-on-pastel convention, but this pill's
  // background is the 12%-opacity tint — black text on it vanished in
  // dark theme.
  function fundChipHtml(chip, text) {
    if (!chip || !chip.bg) return signedHtml(text);
    return '<span class="ins-pill" style="border-color:' + safeColor(chip.bg) +
      ';color:' + safeColor(chip.bg) + ';background:' +
      safeColor(chip.bg) + '1f" title="' + valEsc(chip.range || '') + '">' +
      valEsc(text) + '</span>';
  }

  function renderPositionsTable(d) {
    var box = $('cart-positions');
    if (!box) return;
    var head = '<tr>' +
      '<th class="val-sortable">Ticker</th><th>Nome</th><th>Setor</th>' +
      '<th class="th-num val-sortable" title="ℹ️ Preço médio de compra">PM</th>' +
      // [v2.1.10] PM AJUSTADO (roadmap): o custo REAL das ações depois
      // do que os dividendos já pagaram de volta.
      // [v2.1.12] THE HONEST BASIS (openai's v2.1.10 caveats): lote a
      // lote — cada lote carrega SÓ o provento que recebeu enquanto
      // existiu (vendas removem lotes FIFO com o seu caixa) e o JCP
      // conta LÍQUIDO do IRRF de 15% (como o caixa que caiu na conta).
      '<th class="th-num val-sortable" title="Custo real por ação, lote a lote: o custo dos lotes remanescentes − o provento que ELES receberam (JCP líquido de IRRF 15%) ÷ a quantidade">PM Ajustado</th>' +
      '<th class="th-num val-sortable">Valor Hoje</th>' +
      '<th class="th-num val-sortable">Qtd</th>' +
      '<th class="th-num val-sortable">Total Original</th>' +
      '<th class="th-num val-sortable">Total Hoje</th>' +
      '<th class="th-num val-sortable">Lucro $</th>' +
      '<th class="th-num val-sortable">Lucro %</th>' +
      // [v2.0.19] YOC 12m (the roadmap's ask): proventos recebidos nos
      // últimos 12 meses ÷ o custo médio DESTA posição — o yield que a
      // posição pagou no último ano, com o chip da mesma escada do DY.
      '<th class="th-num val-sortable" title="Proventos recebidos nos últimos 12 meses ÷ custo médio da posição">YOC 12m</th>' +
      '<th></th></tr>';

    var rows = (d.positions || []).map(function(r) {
      var shortFlag = r.short
        ? ' ' + flagHtml('🚨', 'Posição vendida a descoberto (short) — a ' +
            'quantidade está negativa; a cobertura exige compras.') : '';
      // [v1.22] Long in one account + short in another: no consolidated PM.
      var mixFlag = r.mixed
        ? ' ' + flagHtml('🔀', 'Posição mista: long em uma conta e short ' +
            'em outra — o PM consolidado não se aplica; veja por conta.') : '';
      var qtyCell = esc(r.qty) + shortFlag + mixFlag;
      var pmCell = r.pm == null
        ? '<span class="muted" title="' + esc(r.mixed
            ? 'Sem PM consolidado — o mesmo ticker está comprado em uma conta e vendido em outra.'
            : 'Sem cotação') + '">—</span>'
        : valNumHtml(r.pm);
      // [v2.1.10] the adjusted-cost cell: PM ajustado + the adjusted
      // YOC on the tooltip (the same divyield ladder chip the YOC 12m
      // column wears would crowd the table — the number rides plain,
      // the yield on hover).
      // [v2.1.12] the tooltip names the honest basis (per-lot + JCP
      // líquido) — the "—" says WHY it can't be derived (shorts /
      // inplit arrivals have no honest per-lot history here).
      var pmAdjCell = r.pm_adj == null
        ? '<span class="muted" title="' + esc('Sem base por lote' +
            (r.mixed ? ' consolidável (posição mista)' : '') +
            ' — o PM ajustado precisa de um histórico simples: lotes comprados e vendidos, sem short nem inplit (a história dos lotes migrados vive no ticker de origem).') + '">—</span>'
        : '<span class="val-adj-pm" title="' + valEsc(
            'Lote a lote · recebido pelos lotes remanescentes: ' + (r.recv_total_br || '—') +
            ' (JCP líquido de IRRF 15%) · Yield s/ custo ajustado: ' + (r.yoc_adj_br || '—') +
            ' — proventos recebidos pelos lotes ÷ (custo deles − o que receberam)') + '" ' +
            'data-sort-value="' + esc(String(r.pm_adj_raw)) + '">' +
            valNumHtml(r.pm_adj) + '</span>';
      // [v1.22.3] Illiquid paper: the quote is from an OLDER session —
      // say so next to the price ("cotação de 21/11").
      var staleFlag = r.stale_quote && r.quote_date
        ? ' ' + flagHtml('🕰️', 'Cotação de ' + esc(fmtDate(r.quote_date)) +
                         ' — o papel não negociou na última sessão.') : '';
      // [v1.28.3] The Valor Hoje (the row's MAIN price) wears
      // the band pill; PM (a cost basis, not a market price) stays
      // plain — "just apply to main price".
      var priceCell = r.price_pill
        ? homePricePill(r.price_pill, r.price) + staleFlag
        : valNumHtml(r.price) + staleFlag;
      var sellTitle = r.short
        ? '❌ Vender mais ' + esc(r.ticker) + ' (aumentar o short)'
        : '❌ Vender ' + esc(r.ticker) + ' — fecha a posição (ajuste a quantidade para vender menos)';
      var buyTitle = r.short
        ? '✅ Comprar ' + esc(r.ticker) + ' — cobre o short (ajuste a quantidade)'
        : '✅ Comprar mais ' + esc(r.ticker) + ' (aumenta a posição)';
      var sellQty = r.short ? '' : Math.abs(r.raw_qty || 0);
      var buyQty = r.short ? Math.abs(r.raw_qty || 0) : '';
      return '<tr>' +
        '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(r.ticker) + '">' +
          tkPillHtml(r.ticker) + '</a></td>' +
        '<td class="cart-name">' + esc(r.name) + '</td>' +
        '<td class="cart-sector" title="' + esc(r.sector) + '">' + esc(r.sector) + '</td>' +
        '<td class="val-val">' + pmCell + '</td>' +
        '<td class="val-val">' + pmAdjCell + '</td>' +
        '<td class="val-val">' + priceCell + '</td>' +
        '<td class="val-val">' + qtyCell + '</td>' +
        '<td class="val-val">' + valNumHtml(r.cost) + '</td>' +
        '<td class="val-val">' + valNumHtml(r.value) + '</td>' +
        '<td class="val-val">' + valNumHtml(r.profit) + '</td>' +
        '<td class="val-val">' + signedHtml(r.profit_pct) + '</td>' +
        '<td class="val-val" title="' + valEsc('Proventos 12m: ' + (r.received_12m_br || '—') + ' ÷ custo') + '">' +
          (r.yoc_12m_br
            ? fundChipHtml(r.yoc_12m_chip, r.yoc_12m_br)
            : '<span class="muted">—</span>') + '</td>' +
        '<td class="cart-actions">' +
          // [v1.22.3] position-detail drawer — the full PM ladder +
          // proventos of this ticker.
          '<button class="cart-icon-btn" data-pd="' + esc(r.ticker) +
            '" title="🔍 Detalhes da posição — escada de PM, proventos e lucro realizado">🔍</button>' +
          '<button class="cart-icon-btn" data-qb="' + esc(r.ticker) + '" data-qq="' +
            esc(String(buyQty)) + '" title="' + esc(buyTitle) + '">✅</button>' +
          '<button class="cart-icon-btn" data-qs="' + esc(r.ticker) + '" data-qq="' +
            esc(String(sellQty)) + '" title="' + esc(sellTitle) + '">❌</button>' +
        '</td></tr>';
    }).join('');

    var t = d.totals || {};
    var foot = '<tr class="cart-total">' +
      '<td colspan="8">Total</td>' +
      '<td class="val-val">' + valNumHtml(t.value) + '</td>' +
      '<td class="val-val">' + valNumHtml(t.profit) + '</td>' +
      '<td class="val-val">' + signedHtml(t.profit_pct) + '</td>' +
      '<td></td></tr>';

    box.innerHTML = (d.positions && d.positions.length)
      ? '<div class="cart-table-wrap"><table class="val-table cart-table"><thead>' + head +
        '</thead><tbody>' + rows + '</tbody><tfoot>' + foot + '</tfoot></table></div>'
      : '<div class="cart-empty"><h3>Posição zerada</h3><p>Todas as posições ' +
        'já foram vendidas — registre uma nova compra para vê-la aqui.</p></div>';
  }

  // [v1.22.3] The ledger view: FILTER BAR + PAGINATION over GET /txs.
  // Page-1 comes seeded from the positions payload; any filter change
  // re-fetches. Rows render buy/sell AND the corp-event rows (×2 etc).
  var CORP_NAMES = { split: 'Desdobramento', group: 'Grupamento',
                     bonus: 'Bonificação', inplit: 'Inplit',
                     rights: 'Direitos de subscrição' };

  function txFilter_qs() {
    var f = st.txFilters;
    var parts = ['scope=' + encodeURIComponent(scopeStr()),
                 'page=' + st.txPage, 'per_page=50'];
    if (f.ticker) parts.push('ticker=' + encodeURIComponent(f.ticker));
    if (f.type) parts.push('type=' + encodeURIComponent(f.type));
    if (f.from) parts.push('date_from=' + encodeURIComponent(f.from));
    if (f.to) parts.push('date_to=' + encodeURIComponent(f.to));
    if (f.q) parts.push('q=' + encodeURIComponent(f.q));
    return parts.join('&');
  }

  // [v1.22.4] Known-ticker suggestions for the filter (the store's
  // ticker metadata + every position) — the native datalist pops the
  // matches while you type ("KL" → KLBN4, KLBN11…).
  function txTickerOptions() {
    var seen = {};
    var out = [];
    function add(tk) {
      if (tk && !seen[tk]) { seen[tk] = 1; out.push(tk); }
    }
    ((st.pos && st.pos.positions) || []).forEach(function(p) { add(p.ticker); });
    (st.tickers || []).forEach(function(t) { add(t.ticker); });
    (st.txRows || []).forEach(function(t) { add(t.ticker); });
    return out.sort();
  }

  // [v1.22.4] The filter bar is its own builder — the ERROR path keeps
  // it alive (the old code replaced the whole view with the error,
  // wiping the input mid-typing; with prefix filtering the server no
  // longer 400s on partials, but any error must stay non-destructive).
  function txFilterBarHtml() {
    var f = st.txFilters;
    var opts = txTickerOptions().map(function(tk) {
      return '<option value="' + esc(tk) + '"></option>';
    }).join('');
    return '<div class="cart-filterbar">' +
      '<input type="text" id="txf-ticker" maxlength="8" placeholder="Ticker" list="txf-ticker-list" ' +
        'value="' + esc(f.ticker) + '" style="text-transform: uppercase;" aria-label="Filtrar por ticker">' +
      '<datalist id="txf-ticker-list">' + opts + '</datalist>' +
      '<select id="txf-type" aria-label="Filtrar por tipo">' +
        '<option value="">Tipo: todos</option>' +
        '<option value="buy"' + (f.type === 'buy' ? ' selected' : '') + '>✅ Compras</option>' +
        '<option value="sell"' + (f.type === 'sell' ? ' selected' : '') + '>❌ Vendas</option>' +
        '<option value="corp"' + (f.type === 'corp' ? ' selected' : '') + '>🔀 Eventos</option>' +
      '</select>' +
      '<input type="text" id="txf-from" maxlength="10" placeholder="dd/mm/aaaa" ' +
        'inputmode="numeric" value="' + esc(f.from ? fmtDate(f.from) : '') + '" aria-label="Data inicial">' +
      '<span class="cart-filter-sep">→</span>' +
      '<input type="text" id="txf-to" maxlength="10" placeholder="dd/mm/aaaa" ' +
        'inputmode="numeric" value="' + esc(f.to ? fmtDate(f.to) : '') + '" aria-label="Data final">' +
      '<input type="text" id="txf-q" maxlength="80" placeholder="🔎 Buscar (ticker ou nota)" ' +
        'value="' + esc(f.q) + '" aria-label="Buscar">' +
      '<button class="cart-btn" id="txf-clear" title="Limpar filtros">✖</button>' +
      '</div>';
  }

  // [v2.0.12] The Transações Preço cell — the user's ask: "apply color
  // scheme to table Preço on that page". The row's price wears the
  // shared Ações price-band pill (the server ships {pill, text, range}
  // via contract.price_pill — the same palette every main price wears;
  // a zero-price bonificação keeps the plain text: no band for a zero).
  function txPriceCell(t) {
    if (t.price_pill && t.price_pill.pill) {
      return homePricePill(t.price_pill, t.price, ' home-price-pill-xs');
    }
    return valNumHtml(t.price);
  }

  function loadTxs() {
    var box = $('cart-txs');
    if (!box) return;
    // [v2.0.11] The flight token (openai 1.7 — the Caixa/Agenda/Perf
    // loaders had one, these three older ones didn't): a slow response
    // for account A / an older filter could land AFTER the switch to
    // account B / the newer filter and overwrite the fresh table with
    // STALE rows. Both the generation AND the request's own scope+qs
    // are re-checked before anything touches state or the DOM.
    var gen = (st.txsGen = (st.txsGen || 0) + 1);
    var wantScope = scopeStr();
    var wantQs = txFilter_qs();
    box.innerHTML = '<span class="loading">⏳ Carregando transações…</span>';
    api('GET', '/txs?' + wantQs).then(function(res) {
      if (gen !== st.txsGen || scopeStr() !== wantScope) return;
      if (!res.ok) {
        // non-destructive: the bar (with the user's typing) stays.
        renderTxsTable();
        var errBox = $('txf-error');
        if (errBox) {
          errBox.innerHTML = '<div class="error">' +
            esc((res.j && res.j._error) || 'Erro') + '</div>';
        }
        return;
      }
      st.txRows = res.j.rows || [];
      st.txTotal = res.j.total || 0;
      st.txPages = res.j.pages || 1;
      st.txPage = res.j.page || 1;
      renderTxsTable();
    }).catch(function(err) {
      if (gen !== st.txsGen || scopeStr() !== wantScope) return;
      renderTxsTable();
      var errBox = $('txf-error');
      if (errBox) {
        errBox.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
      }
    });
  }

  function renderTxsTable() {
    var box = $('cart-txs');
    if (!box) return;
    var bar = txFilterBarHtml() + '<div id="txf-error"></div>';

    var rows = (st.txRows || []).map(function(t) {
      var buy = t.type === 'buy';
      var corp = t.type === 'corp';
      var flags = '';
      if (t.zero) {
        flags += ' ' + flagHtml('⚠️', 'Preço R$ 0,00 — bonificação: os ativos ' +
                 'entraram sem custo no preço médio.');
      }
      if (t.short) {
        flags += ' ' + flagHtml('🚨', 'Esta venda deixou a posição negativa ' +
                 '(venda a descoberto / short).');
      }
      // [v2.0.19] data-sort-value carries the ISO date (the user's
      // report: clicking 🗓️ Data sorted wrong — the cell text with a
      // trailing flag emoji ("25/03/2026 📝") fell through the anchored
      // BR-date parser and sorted lexicographically, so "29/08/2025 📝"
      // came before "25/03/2026"). The attribute wins over textContent
      // (the v2.0.10 rule).
      var isoDate = brToIso(t.date) || '';
      var dateCell = t.note
        ? '<span title="📝 ' + esc(t.note) + '">' + esc(t.date) + ' ' +
          flagHtml('📝', esc(t.note)) + '</span>'
        : esc(t.date);
      var typeCell = corp
        ? '<span class="cart-type is-corp" title="' +
          // [v1.28.5] per-action tooltip: the re-base story, the
          // inplit migration or the free rights grant.
          esc(t.action === 'rights'
            ? 'Direitos de subscrição — entraram de graça (PM R$ 0,00).'
            : (t.action === 'inplit'
              ? 'Inplit — a posição migrou para ' +
                (t.new_ticker || 'o novo ticker') +
                ' com o custo total intacto.'
              : 'quantidade e PM re-basados; o custo total não muda.')) +
          '">🔀 ' +
          esc(CORP_NAMES[t.action] || 'Evento') + '</span>'
        : '<span class="cart-type ' + (buy ? 'is-buy' : 'is-sell') + '">' +
          (buy ? '✅ Compra' : '❌ Venda') + '</span>';
      return '<tr>' +
        '<td data-sort-value="' + valEsc(isoDate) + '">' + dateCell + flags + '</td>' +
        '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(t.ticker) + '">' +
          tkPillHtml(t.ticker) + '</a></td>' +
        '<td>' + typeCell + '</td>' +
        '<td class="val-val">' + esc(corp ? (t.factor_br || '—') : t.qty) + '</td>' +
        '<td class="val-val">' + (corp ? '<span class="muted">—</span>'
                                        : txPriceCell(t)) + '</td>' +
        '<td class="val-val">' + (corp ? '<span class="muted">—</span>'
                                        : valNumHtml(t.fees)) + '</td>' +
        '<td class="val-val">' + (corp ? '<span class="muted">—</span>'
                                        : valNumHtml(t.total)) + '</td>' +
        '<td class="cart-actions">' +
          '<button class="cart-icon-btn" data-et="' + esc(t.id) + '" title="✏️ Editar">✏️</button>' +
          '<button class="cart-icon-btn" data-dt="' + esc(t.id) + '" title="🗑️ Excluir">🗑️</button>' +
        '</td></tr>';
    }).join('');

    var pager = '<div class="cart-pager">' +
      '<span class="cart-pager-info">' + esc(String(st.txTotal)) +
        ' transação(ões)</span>' +
      '<button class="cart-btn cart-pager-btn" data-tp="prev"' +
        (st.txPage <= 1 ? ' disabled' : '') + '>◀</button>' +
      '<span class="cart-pager-page">' + esc(String(st.txPage)) + ' / ' +
        esc(String(st.txPages)) + '</span>' +
      '<button class="cart-btn cart-pager-btn" data-tp="next"' +
        (st.txPage >= st.txPages ? ' disabled' : '') + '>▶</button>' +
      '</div>';

    box.innerHTML = rows
      ? bar + '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th class="val-sortable">🗓️ Data</th><th>Ticker</th><th>Tipo</th>' +
        '<th class="th-num val-sortable">Qtd</th><th class="th-num val-sortable">Preço</th>' +
        '<th class="th-num val-sortable">Taxas</th><th class="th-num val-sortable">Total</th>' +
        '<th></th></tr></thead><tbody>' + rows + '</tbody></table></div>' + pager +
        '<p class="cart-note-line">ℹ️ Ordem cronológica (mais recentes primeiro) — ' +
        'a página 1 traz o bloco mais novo; 🔀 eventos corporativos não movem dinheiro.</p>'
      : bar + '<div class="cart-empty"><h3>Nenhuma transação</h3>' +
        '<p>Nada com esses filtros — limpe-os ou registre a primeira compra.</p></div>';

    // Filter wiring (re-created each render — the bar is fresh HTML).
    var tkEl = $('txf-ticker'), tyEl = $('txf-type'),
        frEl = $('txf-from'), toEl = $('txf-to'), qEl = $('txf-q');
    brDateMask(frEl); brDateMask(toEl);
    function applyFilters() {
      st.txFilters = {
        ticker: (tkEl.value || '').trim().toUpperCase(),
        type: tyEl.value || '',
        from: brToIso(frEl.value) || '',
        to: brToIso(toEl.value) || '',
        q: (qEl.value || '').trim(),
      };
      st.txPage = 1;
      loadTxs();
    }
    var deb = null;
    function debounced() {
      clearTimeout(deb);
      deb = setTimeout(applyFilters, 350);
    }
    tkEl.addEventListener('input', debounced);
    qEl.addEventListener('input', debounced);
    tyEl.addEventListener('change', applyFilters);
    [frEl, toEl].forEach(function(el) {
      el.addEventListener('change', applyFilters);
    });
    $('txf-clear').addEventListener('click', function() {
      st.txFilters = { ticker: '', type: '', from: '', to: '', q: '' };
      st.txPage = 1;
      loadTxs();
    });
    box.querySelectorAll('[data-tp]').forEach(function(b) {
      b.addEventListener('click', function() {
        var dir = b.getAttribute('data-tp');
        var np = dir === 'prev' ? st.txPage - 1 : st.txPage + 1;
        if (np < 1 || np > st.txPages) return;
        st.txPage = np;
        loadTxs();
      });
    });
  }

  // ══════════════════════════════════════════════════════════════════════
  // [v1.22.3] The three lazy views + the drawer + what-if + undo toast.
  // ══════════════════════════════════════════════════════════════════════

  function kpiCardsHtml(kpis) {
    return '<div class="cart-kpis">' + valKpisHtml(kpis || []) + '</div>';
  }

  // ── 🪙 Proventos per position / yield-on-cost (roadmap 2) ─────────────

  // [v2.0.18] The heatmap's own formatters — the full BRL for the
  // tooltip and the COMPACT read for the 12-column cell (1.234,5 →
  // "1,2k"; 567.8 → "568"; decimals floor to integers, anything under
  // 1000 keeps its natural read).
  function provHeatBRL(v) {
    var neg = v < 0;
    var a = Math.abs(v);
    var parts = a.toFixed(2).split('.');
    var int = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, '.');
    return (neg ? '-R$ ' : 'R$ ') + int + ',' + parts[1];
  }

  // [v2.1.6] the user's ask — the CELL reads the full BRL too ("i
  // guess value, so it should have R$ and ,xx"): the old compact
  // "682" read as a mystery number (DPA? shares?); the cell now shows
  // exactly what the Total column shows, and the 12-column table
  // scrolls horizontally when it needs to.
  function provHeatShort(v) {
    return provHeatBRL(v);
  }

  function loadProventos() {
    var box = $('cart-proventos');
    if (!box) return;
    // [v2.0.11] same flight token as loadTxs (openai 1.7): a slow
    // account-A response can no longer overwrite account B's pane.
    var gen = (st.provGen = (st.provGen || 0) + 1);
    var wantScope = scopeStr();
    // [v2.0.19] The events-year selector's flight rides the same token
    // (a slow year-A fetch can't paint year B's pane).
    var wantYear = st.provYear || '';
    box.innerHTML = '<span class="loading">⏳ Calculando proventos…</span>';
    api('GET', '/proventos?scope=' + encodeURIComponent(wantScope) +
        (wantYear ? '&year=' + encodeURIComponent(wantYear) : ''))
      .then(function(res) {
        if (gen !== st.provGen || scopeStr() !== wantScope) return;
        renderProventos(res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' });
      })
      .catch(function(err) {
        if (gen !== st.provGen || scopeStr() !== wantScope) return;
        renderProventos({ _error: 'Erro: ' + err.message });
      });
  }

  function renderProventos(j) {
    var box = $('cart-proventos');
    if (!box) return;
    if (j._error) {
      box.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
      return;
    }
    if (j.empty) {
      box.innerHTML = '<div class="cart-empty"><h3>💡 Sem dados ainda</h3>' +
        '<p>Registre transações para ver os proventos recebidos por posição.</p></div>';
      return;
    }
    // [v2.1.5] THE SUB-TAB BAR — the Proventos view reads in THREE passes
    // now (the old single flow stayed the first one, untouched): 📋
    // Eventos recebidos (por ativo + o mapa ano × mês + a tabela de
    // eventos — everything the /proventos payload carries), 🔮 Previsão
    // (the 30/60/90-day cash calendar, off the AGENDA payload's own
    // forecast block) and 🌱 Sustentabilidade (the payout × lucro × FCO
    // coverage badges). The active sub-tab rides st.provTab (the
    // st.provYear precedent — it survives re-renders); a switch re-runs
    // loadProventos so the active pane's own loader runs with its own
    // flight token — the same lazy-refetch cadence every view pill
    // uses. The stashed payload (st.provLast) feeds the client-side
    // type/month filters without a refetch.
    st.provLast = j;
    var tab = st.provTab || 'eventos';
    var pill = function(key, label, tip) {
      return '<button class="cart-pill' + (tab === key ? ' is-active' : '') +
        '" data-provtab="' + key + '" title="' + esc(tip) + '">' + label + '</button>';
    };
    box.innerHTML =
      '<div class="cart-viewbar cart-subviewbar"><div class="cart-pills" role="group" aria-label="Proventos">' +
      pill('eventos', '📋 Eventos recebidos',
        'O que já caiu: por ativo, o mapa ano × mês e cada evento recebido') +
      pill('previsao', '🔮 Previsão',
        'O calendário de recebimentos — janelas de 30/60/90 dias, garantido vs estimado') +
      pill('sust', '🌱 Sustentabilidade',
        'Payout × lucro × FCO de cada ativo em carteira — quem distribui dentro do que ganha') +
      '</div></div>' +
      '<div id="cart-prov-eventos" class="cart-view"' +
        (tab === 'eventos' ? '' : ' hidden') + '></div>' +
      '<div id="cart-prov-previsao" class="cart-view"' +
        (tab === 'previsao' ? '' : ' hidden') + '></div>' +
      '<div id="cart-prov-sust" class="cart-view"' +
        (tab === 'sust' ? '' : ' hidden') + '></div>';
    box.querySelectorAll('[data-provtab]').forEach(function(b) {
      b.addEventListener('click', function() {
        if (b.getAttribute('data-provtab') === (st.provTab || 'eventos')) return;
        st.provTab = b.getAttribute('data-provtab');
        loadProventos();
      });
    });
    renderProvEventos(j);
    if (tab === 'previsao') loadProvPrevisao();
    if (tab === 'sust') loadProvSust();
  }

  // The first sub-tab's own body — the old single flow, untouched
  // except for the [v2.1.5] type pills + the heatmap drill-down.
  function renderProvEventos(j) {
    var pane = $('cart-prov-eventos');
    if (!pane) return;
    var html = kpiCardsHtml(j.kpis);
    // [v2.1.10] THE PASSIVE-INCOME GOAL BAR (roadmap, ~90% reuse): the
    // server computes the read (12m monthly average ÷ the user's goal,
    // settings key portfolio.income_goal); the bar carries the progress
    // and the KPI beside it names the numbers.
    if (j.income_goal && j.income_goal.goal > 0) {
      var ig = j.income_goal;
      var pctFill = Math.max(0, Math.min(100, ig.pct));
      html += '<div class="prov-goal" title="Média mensal dos últimos 12 ' +
        'meses (' + valEsc(ig.avg_br) + ') rumo à meta de ' +
        valEsc(ig.goal_br) + '/mês — configure em Configurações → Carteira">' +
        '<div class="prov-goal-head"><span>🎯 Meta de renda passiva</span>' +
        '<span class="prov-goal-read">' + valEsc(ig.avg_br) + ' de ' +
        valEsc(ig.goal_br) + '/mês · ' + valEsc(ig.pct_br) + '</span></div>' +
        '<div class="prov-goal-bar" role="progressbar" aria-valuemin="0" ' +
        'aria-valuemax="100" aria-valuenow="' + pctFill + '"' +
        ' aria-label="Progresso da meta de renda passiva">' +
        '<div class="prov-goal-fill' + (ig.pct >= 100 ? ' is-done' : '') +
        '" style="width:' + pctFill + '%"></div></div></div>';
    }
    if ((j.by_ticker || []).length) {
      html += '<div class="cart-sec-head"><h3>🪙 Por ativo</h3></div>' +
        '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Ticker</th><th>Nome</th><th class="th-num">Eventos</th>' +
        '<th class="th-num">Qtd atual</th><th class="th-num">PM</th>' +
        '<th class="th-num">Recebido</th><th class="th-num">A receber</th>' +
        '<th class="th-num" title="Yield sobre o custo — total recebido ÷ custo atual">YOC</th>' +
        // [v2.0.19] DY 12m (the roadmap's ask): proventos recebidos nos
        // últimos 12 meses ÷ o preço ATUAL — the buy-more/skip number
        // (YOC lê o custo; DY lê o preço; a divergência é o sinal).
        '<th class="th-num" title="Dividend yield 12m — recebido nos últimos 12 meses ÷ preço atual">DY 12m</th>' +
        // [v2.0.11] th-num (the user's report): the Período header was
        // left-aligned while its data cells ride the generic
        // ``.val-table td:last-child`` right-align — the column read
        // diagonally off its data.
        '<th class="th-num">Período</th></tr></thead><tbody>' +
        j.by_ticker.map(function(r) {
          return '<tr>' +
            '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(r.ticker) + '">' +
              tkPillHtml(r.ticker) + '</a></td>' +
            '<td class="cart-name" title="' + esc(r.name) + '">' + esc(r.name) + '</td>' +
            '<td class="val-val">' + esc(String(r.events)) + '</td>' +
            '<td class="val-val">' + esc(r.qty_br) + '</td>' +
            '<td class="val-val">' + (r.pm_br ? valNumHtml(r.pm_br) : '<span class="muted">—</span>') + '</td>' +
            '<td class="val-val">' + valNumHtml(r.received_br) + '</td>' +
            '<td class="val-val">' + (r.pending_br ? valNumHtml(r.pending_br) : '<span class="muted">—</span>') + '</td>' +
            '<td class="val-val">' + (r.yoc_br ? signedHtml(r.yoc_br) : '<span class="muted">—</span>') + '</td>' +
            '<td class="val-val">' + (r.dy_12m_br
              ? fundChipHtml(r.dy_12m_chip, r.dy_12m_br)
              : '<span class="muted">—</span>') + '</td>' +
            '<td>' + esc(r.first_ex_br) + ' → ' + esc(r.last_ex_br) + '</td></tr>';
        }).join('') + '</tbody></table></div>';
    } else {
      html += '<div class="cart-empty"><h3>Sem proventos registrados</h3>' +
        '<p>Nenhum evento (B3 provents + agenda Dados de Mercado) ' +
        'encontrou posição nas datas com dos seus tickers — sincronize ' +
        'as fontes <b>dividendos</b> e <b>ddm-dividends</b> na página ' +
        'Sincronização se faltar histórico.</p></div>';
    }
    // [v2.1.5] TYPE PILLS — "Todos · Dividendo · JCP · Rendimento ·
    // Restituição" (type_keys div/jcp/rend/rest; at_monetaria exists
    // in the palette but the roadmap keeps the four + Todos). They
    // filter ONLY the events table CLIENT-SIDE: the heatmap cells are
    // pre-aggregated server-side and cannot be split per-type, so the
    // map gets visually DIMMED while a type filter is on (the wrapper's
    // own title explains — never a silent lie). The state rides the
    // module-scoped _provFilterState (the _alertTabState precedent: it
    // must survive re-renders AND a re-boot of this page's closure).
    var hasHeat = !!(j.heatmap && j.heatmap.years && j.heatmap.years.length);
    var hasEvents = !!((j.events || []).length || (j.events_years || []).length);
    if (hasHeat || hasEvents) {
      var PROV_TYPES = [['', 'Todos'], ['div', 'Dividendo'], ['jcp', 'JCP'],
                        ['rend', 'Rendimento'], ['rest', 'Restituição']];
      html += '<div class="cart-provtype-bar">' +
        '<span class="scr-filter-label">Tipo</span>' +
        PROV_TYPES.map(function(t) {
          return '<button class="cart-pill' +
            (_provFilterState.type === t[0] ? ' is-active' : '') +
            '" data-provtype="' + t[0] + '"' +
            ' title="Filtrar a tabela de eventos por ' + t[1] + '">' +
            t[1] + '</button>';
        }).join('') +
        (_provFilterState.type
          ? '<span class="muted">filtra a tabela — o heatmap soma todos os tipos</span>'
          : '') +
        '</div>';
    }
    // [v2.0.18] THE ANO × MÊS HEATMAP (mistral #3 + openai #1-adjacent —
    // the user green-lit it this round): one row per year, twelve
    // columns, proventos RECEIVED per month (payment dates — the same
    // gross-long convention the "Recebido" card reads). The "which
    // months pay me" cash-flow question the Histórico table answers
    // only by mental arithmetic. Intensity = value / the year set's
    // max (color-mix over the theme's own success color); the compact
    // cell text keeps 12 columns readable, the full BRL rides the
    // tooltip.
    if (hasHeat) {
      var hm = j.heatmap;
      var mx = hm.max || 0;
      var cells = hm.cells || {};
      var MO = ['jan','fev','mar','abr','mai','jun',
                'jul','ago','set','out','nov','dez'];
      html += '<div class="cart-sec-head"><h3>🔥 Recebido por mês</h3></div>' +
        // [v2.1.5] the dim wrapper — see the type pills above.
        '<div class="prov-heat-wrap' + (_provFilterState.type ? ' is-dimmed' : '') + '"' +
        (_provFilterState.type
          ? ' title="O heatmap soma TODOS os tipos de provento — o filtro de tipo vale só para a tabela de eventos abaixo"'
          : '') + '>' +
        '<div class="cart-table-wrap"><table class="val-table prov-heat"><thead><tr>' +
        '<th>Ano</th>' +
        MO.map(function(m) { return '<th class="th-num">' + m + '</th>'; }).join('') +
        '<th class="th-num">Total</th></tr></thead><tbody>' +
        hm.years.map(function(y) {
          var row = cells[y] || [];
          var yearTotal = 0;
          var tds = row.map(function(v, mi) {
            if (!v) return '<td class="prov-heat-cell is-empty" title="' +
              y + ' · ' + MO[mi] + ': sem provento recebido">·</td>';
            yearTotal += v;
            var pct = mx > 0
              ? Math.round(14 + 62 * Math.min(1, v / mx)) : 30;
            // [v2.1.5] the paid cell is a DRILL-DOWN now: one click
            // filters the events table to this year+month (the title
            // says so — discoverability without new chrome).
            return '<td class="prov-heat-cell is-click" style="background:color-mix(' +
              'in srgb, var(--color-success) ' + pct + '%, transparent)"' +
              ' data-hmy="' + esc(String(y)) + '" data-hmm="' + mi + '"' +
              ' title="' + y + ' · ' + MO[mi] + ': ' + provHeatBRL(v) +
              ' — clique para filtrar a tabela de eventos">' +
              provHeatShort(v) + '</td>';
          }).join('');
          return '<tr><td class="cart-name"><b>' + esc(String(y)) + '</b></td>' +
            tds + '<td class="val-val"><b>' + provHeatBRL(yearTotal) + '</b></td></tr>';
        }).join('') + '</tbody></table></div></div>';
    }
    // [v2.0.19] The events-year selector (the user's ask: "there is an
    // unnecessary scroll there, instead we can have like Tudo, auto
    // populated years like 2026, 2025 to select period") — the inner
    // scroll is GONE (the table renders full length inside the page's
    // own flow); the selector rides the header (server-filtered, the
    // same flight token).
    if (hasEvents) {
      // [v2.1.5] the client-side filters (type pills + heatmap drill-down
      // month) compose with the server-side year selector: the month
      // filter matches the PAY date (the heatmap's own aggregation key),
      // the count line reads "(filtro: N de M)" while a filter is on.
      var evRows = provFilteredEvents(j.events || []);
      var evNote = '';
      if (_provFilterState.type || _provFilterState.month) {
        evNote = ' <span class="muted">(filtro: ' + evRows.length + ' de ' +
          (j.events || []).length + ')</span>';
      } else if (j.events_total > j.events.length) {
        evNote = ' <span class="muted">(mostrando ' + j.events.length + ' de ' +
          j.events_total + ')</span>';
      }
      // the "mar/2026 ✕" clear chip beside the year selector (the
      // drill-down's own undo — one click back to the whole year).
      var hmChip = _provFilterState.month
        ? '<button class="prov-hm-chip" data-hmclear="1" ' +
          'title="Limpar o filtro de mês (o seletor de ano segue como está)">' +
          fmtMonth(_provFilterState.month) + ' ✕</button>'
        : '';
      // [v2.1.7] THE PICKER MOVES BESIDE THE TABLE NAME (the user's ask:
      // "move the selection box with Ano … right after the table name") —
      // the label rides IMMEDIATELY after the title (the .cart-year-beside
      // modifier drops the margin-left:auto push that pinned it to the
      // page's right edge), the drill-down chip right after it.
      html += '<div class="cart-sec-head"><h3>📋 Eventos recebidos' + evNote + '</h3>' +
        '<label class="cart-year-picker cart-year-beside">Ano ' +
        '<select id="prov-year-sel">' +
        '<option value="">' + (j.events_year ? 'Tudo' : 'Tudo ✓') + '</option>' +
        (j.events_years || []).map(function(y) {
          var sel = (y === j.events_year) ? ' selected' : '';
          return '<option value="' + valEsc(y) + '"' + sel + '>' +
            valEsc(y) + '</option>';
        }).join('') + '</select></label>' + hmChip + '</div>' +
        '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Data com</th><th>Pagamento</th><th>Ticker</th><th>Tipo</th>' +
        '<th class="th-num">R$/ação</th><th class="th-num">Qtd na data</th>' +
        '<th class="th-num">Valor</th></tr></thead><tbody>' +
        (evRows.length
          ? evRows.map(function(e) {
            return '<tr>' +
              '<td>' + esc(e.ex_br) + (e.future ? ' ' + flagHtml('⏳',
                'Pagamento futuro — direito já garantido na data com.') : '') + '</td>' +
              '<td>' + (e.pay_br ? esc(e.pay_br) : '—') + '</td>' +
              // [v2.0.11] the ticker pill + Tipo badge (the Agenda's ask,
              // on the twin table for the same reading).
              '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(e.ticker) + '">' +
                tkPillHtml(e.ticker) + '</a></td>' +
              '<td>' + provTypeBadge(j, e.type_key, e.type) + '</td>' +
              '<td class="val-val">' + esc(e.rate_br) +
                (e.source === 'ddm' ? ' ' + flagHtml('🅓',
                  'Evento da agenda Dados de Mercado — fora do provents da B3.') : '') + '</td>' +
              '<td class="val-val">' + esc(e.qty_br) +
                (e.debit_br ? ' ' + flagHtml('🚨', 'Short na data com: ' + e.debit_br +
                  ' debitados (quem vende a descoberto paga o provento).') : '') + '</td>' +
              '<td class="val-val">' + valNumHtml(e.valor_br) + '</td></tr>';
            }).join('')
          : '<tr><td colspan="7"><span class="muted">Nenhum evento com este filtro.</span></td></tr>') +
        '</tbody></table></div>';
    }
    if ((j.notes || []).length) {
      html += '<ul class="cart-notes-list">' +
        j.notes.map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
        '</ul>';
    }
    pane.innerHTML = html;
    var yearSel = $('prov-year-sel');
    if (yearSel) yearSel.addEventListener('change', function() {
      st.provYear = yearSel.value || '';
      loadProventos();
    });
    // [v2.1.5] the TYPE pills — a click re-renders THIS pane from the
    // stashed payload (no refetch: the filter reads the rows the table
    // already carries; "Todos" clears it).
    pane.querySelectorAll('[data-provtype]').forEach(function(b) {
      b.addEventListener('click', function() {
        var want = b.getAttribute('data-provtype') || '';
        if (want === _provFilterState.type) return;
        _provFilterState.type = want;
        renderProvEventos(st.provLast);
      });
    });
    // [v2.1.5] the HEATMAP DRILL-DOWN — the click sets the month filter
    // (module state: it must survive the loadProventos re-render the
    // year change triggers) and COMPOSES with the year selector: a
    // different year switches the selector too (the table's 300-row
    // server cap makes "Tudo" an unreliable source for old months);
    // the same year re-renders from the stash.
    pane.querySelectorAll('td[data-hmy]').forEach(function(cell) {
      cell.addEventListener('click', function() {
        var y = cell.getAttribute('data-hmy') || '';
        var mi = parseInt(cell.getAttribute('data-hmm'), 10);
        if (!y || isNaN(mi)) return;
        _provFilterState.month = y + '-' + ('0' + (mi + 1)).slice(-2);
        if (String(st.provYear || '') !== y) {
          st.provYear = y;
          loadProventos();
        } else {
          renderProvEventos(st.provLast);
        }
      });
    });
    var hmClear = pane.querySelector('[data-hmclear]');
    if (hmClear) hmClear.addEventListener('click', function() {
      _provFilterState.month = '';
      renderProvEventos(st.provLast);
    });
  }

  // [v2.1.5] the events-table client filter — type pill + drill-down
  // month ("AAAA-MM" on the PAY date, the heatmap's own key).
  function provFilteredEvents(rows) {
    var type = _provFilterState.type;
    var month = _provFilterState.month;
    if (!type && !month) return rows;
    return rows.filter(function(e) {
      if (type && e.type_key !== type) return false;
      if (month && String(e.pay_date || '').slice(0, 7) !== month) return false;
      return true;
    });
  }

  // ── [v2.1.5] 🔮 Proventos → Previsão sub-tab — the cash calendar ──────
  //    (the user's ask: "when does money land in the next quarter, and
  //    how much" — the AGENDA payload's own forecast block, one payload
  //    two reads: the 30/60/90-day windows + the dated rows sorted by
  //    payment date, firm vs estimado, per account).
  function loadProvPrevisao() {
    var pane = $('cart-prov-previsao');
    if (!pane) return;
    // its own flight token (the sub-tab shares the pane with two other
    // loaders — a slow account-A flight can't paint account B's calendar).
    var gen = (st.provFcGen = (st.provFcGen || 0) + 1);
    var wantScope = scopeStr();
    pane.innerHTML = '<span class="loading">⏳ Montando a previsão…</span>';
    api('GET', '/agenda?scope=' + encodeURIComponent(wantScope))
      .then(function(res) {
        if (gen !== st.provFcGen || scopeStr() !== wantScope) return;
        renderProvPrevisao(res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' });
      })
      .catch(function(err) {
        if (gen !== st.provFcGen || scopeStr() !== wantScope) return;
        renderProvPrevisao({ _error: 'Erro: ' + err.message });
      });
  }

  function renderProvPrevisao(j) {
    var pane = $('cart-prov-previsao');
    if (!pane) return;
    if (j._error) {
      pane.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
      return;
    }
    // the honest empty states (the agenda's own early-returns — no
    // forecast block rides them; "no_rows" falls through to the
    // friendlier "Nada à frente" below).
    if (j.empty && j.empty !== 'no_rows') {
      var eMsg = j.empty === 'no_users'
        ? 'Crie um usuário e uma conta para começar.'
        : j.empty === 'no_accounts' ? 'Crie uma conta para começar.'
        : 'Registre transações para ver a previsão de recebimentos.';
      pane.innerHTML = '<div class="cart-empty"><h3>💡 Sem dados ainda</h3>' +
        '<p>' + eMsg + '</p></div>';
      return;
    }
    var fc = j.forecast || null;
    if (!fc || !(fc.rows || []).length) {
      pane.innerHTML = '<div class="cart-empty"><h3>Nada à frente</h3>' +
        '<p>Nenhum pagamento com data à vista para os tickers que este ' +
        'escopo mantém — a previsão cresce quando as empresas anunciam.</p></div>';
      return;
    }
    // the three window KPIs (30/60/90 dias — the net that lands in each
    // window; the tooltip carries the count + how many are firm).
    var wk = function(days) {
      var w = (fc.windows || {})[String(days)] || {};
      return {
        label: days + ' dias',
        value: w.net_br || 'R$ 0,00',
        tooltip: (w.count || 0) + ' pagamento(s) · ' + (w.firm || 0) +
          ' com direito garantido (data com passada)'
      };
    };
    var html = kpiCardsHtml([wk(30), wk(60), wk(90)]);
    // the overdue tail (payments whose date already passed but stayed in
    // the forecast — the Agenda's 📥 Recebimentos owns the reconciliation).
    var od = fc.overdue || {};
    if (od.count > 0 && od.net_br) {
      html += '<div class="home-note">⏳ ' + od.count +
        ' pagamento(s) com data já passada ainda não confirmado(s) — ' +
        valNumHtml(od.net_br) + ' (confira em 📅 Agenda → 📥 Recebimentos).</div>';
    }
    // [v2.1.11] the table is SORTABLE (the user's ask: "make this
    // table sortable") — the sort state rides st.fcSort {key, dir};
    // the payload's own order (payment date) is the default. The
    // [v2.1.11] column rework rides here too (the user's asks: "split
    // type (dividendos, jcp) into a new column and move them both to
    // before Data pagamento" + "apply DPA column the DPA color
    // scheme"): Ticker · Tipo · Data pagamento · Conta · Qtd · DPA
    // (chip) · Líquido · Situação.
    st.provFc = j;
    html += fcTableHtml(fc);
    pane.innerHTML = html;
    wireFcSort(pane);
  }

  // [v2.1.11] The sortable 📅 Próximos pagamentos table — the header
  // click re-sorts the payload's rows and re-renders just the table.
  function fcTableHtml(fc) {
    var rows = (fc.rows || []).slice(0);
    var sk = st.fcSort && st.fcSort.key;
    var dir = st.fcSort ? st.fcSort.dir : 1;
    if (sk) {
      var val = function(r) {
        if (sk === 'ticker') return String(r.ticker || '');
        if (sk === 'type') return String(r.type || '');
        if (sk === 'pay') return String(r.pay || '9999') + '|' +
          String(r.ticker || '');
        if (sk === 'account') return String(r.account || '');
        if (sk === 'qty') return parseFloat(r.qty) || 0;
        if (sk === 'rate') return parseFloat(r.rate) || 0;
        if (sk === 'net') return parseFloat(r.net) || 0;
        return String(r.status || '');
      };
      rows.sort(function(a, b) {
        var va = val(a), vb = val(b);
        if (va < vb) return -1 * dir;
        if (va > vb) return 1 * dir;
        return 0;
      });
    }
    var h = '<div class="cart-sec-head"><h3>📅 Próximos pagamentos' +
      (fc.rows_total > fc.rows.length
        ? ' <span class="muted">(mostrando ' + fc.rows.length + ' de ' +
          fc.rows_total + ')</span>' : '') + '</h3></div>' +
      '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
      '<th class="fc-sortable" data-fc-sort="ticker">Ticker</th>' +
      '<th class="fc-sortable" data-fc-sort="type">Tipo</th>' +
      '<th class="fc-sortable" data-fc-sort="pay">Data pagamento</th>' +
      '<th class="fc-sortable" data-fc-sort="account">Conta</th>' +
      '<th class="th-num fc-sortable" data-fc-sort="qty">Quantidade</th>' +
      '<th class="th-num fc-sortable" data-fc-sort="rate">DPA</th>' +
      '<th class="th-num fc-sortable" data-fc-sort="net">Líquido</th>' +
      '<th class="fc-sortable" data-fc-sort="status">Situação</th></tr></thead><tbody>';
    rows.forEach(function(r) {
      // the Líquido: net_br arrives "R$ X,XX" (a short's payable can
      // read "R$ -X,XX") — valNumHtml already paints the negative red;
      // a SHORT's own row reads the warm tint + the A PAGAR status.
      var net = valNumHtml(r.net_br);
      var stCell;
      if (r.short) {
        stCell = '<b class="val-neg" title="' + valEsc(r.status ||
          'Vendido a descoberto na data com — quem está short PAGA o provento') +
          '">A PAGAR (short)</b>';
      } else if (r.firm) {
        stCell = '<span title="' + valEsc(r.status ||
          'Direito garantido — a data com já passou') + '">✅ direito garantido</span>';
      } else {
        stCell = '<span class="muted" title="' + valEsc(r.status ||
          'Estimado — aguardando assembleia/publicação') + '">🔵 estimado</span>';
      }
      // [v2.1.11] the DPA column wears the chip (the payload's own
      // {bg, color, range} — the same scheme every proventos table
      // wears); a payload without colors falls back to plain text.
      var dpaCell = esc(r.rate_br || '—');
      if (r.dpa && r.dpa.bg) {
        dpaCell = '<span class="dpa-chip" style="background:' +
          safeColor(r.dpa.bg) + ';color:' + safeColor(r.dpa.color) +
          '" title="Faixa de valor (DPA): ' + valEsc(r.dpa.range || '') +
          '">' + dpaCell + '</span>';
      }
      h += '<tr' + (r.short ? ' class="liq-thin"' : '') + '>' +
        '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(r.ticker) + '">' +
          tkPillHtml(r.ticker) + '</a></td>' +
        '<td>' + provTypeBadge(st.provFc, r.type_key, r.type) + '</td>' +
        '<td><b>' + esc(r.pay_br || r.pay || '—') + '</b></td>' +
        '<td class="cart-name" title="' + esc(r.account) + '">' + esc(r.account) + '</td>' +
        '<td class="val-val">' + esc(r.qty_br) + '</td>' +
        '<td class="val-val">' + dpaCell + '</td>' +
        '<td class="val-val">' + net + '</td>' +
        '<td>' + stCell + '</td></tr>';
    });
    return h + '</tbody></table></div>';
  }
  function wireFcSort(pane) {
    if (!pane) return;
    pane.querySelectorAll('[data-fc-sort]').forEach(function(th) {
      th.addEventListener('click', function() {
        var key = th.getAttribute('data-fc-sort');
        var cur = st.fcSort || {};
        st.fcSort = (cur.key === key)
          ? { key: key, dir: -(cur.dir || 1) }
          : { key: key, dir: 1 };
        var fc = (st.provFc && st.provFc.forecast) || null;
        if (!fc) return;
        var old = pane.querySelector('.cart-table-wrap');
        if (old) {
          // the re-render swaps ONLY the table-wrap node — fcTableHtml
          // ships TWO top-level nodes (sec-head + table-wrap) and the
          // old replaceWith(firstChild) silently dropped the table.
          var wrap = document.createElement('div');
          wrap.innerHTML = fcTableHtml(fc);
          var fresh = wrap.querySelector('.cart-table-wrap');
          if (fresh) old.replaceWith(fresh);
        }
        wireFcSort(pane);
      });
    });
  }

  // ── [v2.1.5] 🌱 Proventos → Sustentabilidade sub-tab — the payout ×
  //    lucro × FCO read of the CURRENTLY-HELD book (every payer wearing
  //    the coverage badge, weighted by the position — a red badge on 2%
  //    of the book is not the same risk as on 25%).
  //    [v2.1.7] THE TAB MEMO (the user's report: "takes a while to
  //    calculate and everytime i go to that tab, it calculates again"):
  //    the payload is memoized per SCOPE for the session (st.sustMemo —
  //    the same memo pattern st.txRows uses): a re-open renders
  //    INSTANTLY from the memo, no spinner, no re-walk. The memo busts
  //    on a scope switch (different key), on a reload (reload()), or on
  //    the 🔄 Atualizar button (force). The server side already runs on
  //    the per-ticker webui_payloads cache — the memo only kills the
  //    repeat VISIT cost (the replay + the quotes + the recv-12m walk
  //    on every click).
  function loadProvSust(force) {
    var pane = $('cart-prov-sust');
    if (!pane) return;
    var wantScope = scopeStr();
    if (!force && st.sustMemo && st.sustMemo.scope === wantScope &&
        st.sustMemo.j) {
      renderProvSust(st.sustMemo.j);
      return;
    }
    var gen = (st.provSustGen = (st.provSustGen || 0) + 1);
    pane.innerHTML = '<span class="loading">⏳ Calculando sustentabilidade…</span>';
    api('GET', '/sustentabilidade?scope=' + encodeURIComponent(wantScope))
      .then(function(res) {
        if (gen !== st.provSustGen || scopeStr() !== wantScope) return;
        var j = res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' };
        if (res.ok && j && !j._error) st.sustMemo = { scope: wantScope, j: j };
        renderProvSust(j);
      })
      .catch(function(err) {
        if (gen !== st.provSustGen || scopeStr() !== wantScope) return;
        renderProvSust({ _error: 'Erro: ' + err.message });
      });
  }

  function renderProvSust(j) {
    var pane = $('cart-prov-sust');
    if (!pane) return;
    if (j._error) {
      pane.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
      return;
    }
    if (j.empty) {
      var msg = j.empty === 'no_users' ? 'Crie um usuário e uma conta para começar.'
        : j.empty === 'no_accounts' ? 'Crie uma conta para começar.'
        : j.empty === 'no_txs' ? 'Registre transações para ver a sustentabilidade dos proventos.'
        : j.empty === 'no_positions'
          ? 'Nenhuma posição aberta — a sustentabilidade lê o que você mantém.'
          : 'Sem dados de payout/lucro para os ativos em carteira — sincronize ' +
            'as fontes fundamentalistas e tente de novo.';
      pane.innerHTML = '<div class="cart-empty"><h3>💡 Sem dados ainda</h3>' +
        '<p>' + msg + '</p></div>';
      return;
    }
    var c = j.counts || {};
    var html = '<div class="home-note">🎯 <b>' + (c.vermelho || 0) + ' de ' +
      (c.total || 0) + '</b> em vermelho · <b>' + (c.verde || 0) + '</b> verdes' +
      ' <span class="muted">(payout = DPA ÷ lucro por ação — o peso é o da posição)</span>' +
      ' <button class="cart-btn" data-sust-refresh title="Recalcular agora (o memo da aba descarta o resultado anterior)">🔄 Atualizar</button></div>';
    var rows = j.rows || [];
    if (rows.length) {
      html += '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Ticker</th><th>Nome</th><th class="th-num">Peso</th>' +
        '<th title="O veredicto do payout × lucro × FCO — passe o mouse">Sustentabilidade</th>' +
        // [v2.1.7] the Payout column wears the user's own Google-Sheets
        // ladder (skills/_colors/payout.py — the same chip the Comparação
        // grid's Payout column reads): the 8-band conditional formatting,
        // the range on the tooltip.
        '<th class="th-num" title="DPA ÷ lucro por ação (12 meses) — a faixa é a sua planilha (passe o mouse)">Payout</th>' +
        '<th class="th-num" title="Distribuição estimada ÷ fluxo de caixa operacional">Cobertura FCO</th>' +
        '<th class="th-num">Lucro 12m</th>' +
        // [v2.1.7] THE TOTAL PAYOUT AMOUNT column (the user's ask: "add a
        // column after Lucro 12m to display the amount is total payout")
        // — payout × lucro: the R$ the company distributed in the last
        // 12 months.
        '<th class="th-num" title="Total distribuído 12m — payout × lucro líquido (o DVA total)">Distribuição 12m</th>' +
        '<th class="th-num">Recebido 12m</th></tr></thead><tbody>' +
        rows.map(function(r) {
          return '<tr>' +
            '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(r.ticker) + '">' +
              tkPillHtml(r.ticker) + '</a></td>' +
            '<td class="cart-name" title="' + esc(r.note || r.name) + '">' + esc(r.name) + '</td>' +
            '<td class="val-val">' + esc(r.weight_br || '—') + '</td>' +
            '<td>' + (r.has_data ? sustBadgeHtml(r.badge, r.note)
                                : sustBadgeHtml(null, r.note)) + '</td>' +
            '<td class="val-val">' + (r.payout_br ? valChipHtml(r.payout_chip, r.payout_br)
              : '<span class="muted">—</span>') + '</td>' +
            '<td class="val-val">' + (r.cobertura_fco_br ? esc(r.cobertura_fco_br)
              : '<span class="muted">—</span>') + '</td>' +
            '<td class="val-val">' + (r.lucro_liquido_br ? valNumHtml(r.lucro_liquido_br)
              : '<span class="muted">—</span>') + '</td>' +
            '<td class="val-val">' + (r.distribuicao_est_br ? valNumHtml(r.distribuicao_est_br)
              : '<span class="muted">—</span>') + '</td>' +
            '<td class="val-val">' + (r.recv12_br ? valNumHtml(r.recv12_br)
              : '<span class="muted">—</span>') + '</td></tr>';
        }).join('') + '</tbody></table></div>';
    }
    if ((j.missing_quotes || []).length) {
      html += '<p class="cart-note-line">ℹ️ Sem cotação para ' +
        esc(j.missing_quotes.join(', ')) + ' — fora dos pesos acima.</p>';
    }
    if ((j.notes || []).length) {
      html += '<ul class="cart-notes-list">' +
        j.notes.map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
        '</ul>';
    }
    pane.innerHTML = html;
  }

  // ── 💰 Caixa: aportes/retiradas + o saldo [v2.0.9] ──────────────────────
  function loadCaixa() {
    var box = $('cart-caixa');
    if (!box) return;
    // [v2.0.10] The flight token (the external review's 1.10): a slow
    // in-flight response for account A used to land AFTER the switch to
    // account B and overwrite B's freshly rendered pane — every lazy
    // view now bumps its own counter and a superseded flight (success
    // OR rejection) renders nothing.
    var gen = (st.caixaGen = (st.caixaGen || 0) + 1);
    box.innerHTML = '<span class="loading">⏳ Calculando o caixa…</span>';
    api('GET', '/funds?scope=' + encodeURIComponent(scopeStr()))
      .then(function(res) {
        if (gen !== st.caixaGen) return;
        renderCaixa(res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' });
      })
      .catch(function(err) {
        if (gen !== st.caixaGen) return;
        renderCaixa({ _error: 'Erro: ' + err.message });
      });
  }

  function renderCaixa(j) {
    var box = $('cart-caixa');
    if (!box) return;
    if (j._error) {
      box.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
      return;
    }
    if (j.empty) {
      box.innerHTML = '<div class="cart-empty"><h3>💡 Sem dados ainda</h3>' +
        '<p>Registre transações para ver o caixa da conta.</p></div>';
      return;
    }
    // [v2.1.10] THE PROJEÇÃO SUBTAB (roadmap — the 90-day cash-flow
    // projection): the same pill bar the Evolução view wears, the
    // movements pane untouched + the lazy 🔮 Projeção pane (the chart
    // mounts only while visible — the perf-tab precedent).
    var tab = st.caixaTab || 'mov';
    var pill = function(key, label, tip) {
      return '<button class="cart-pill' + (tab === key ? ' is-active' : '') +
        '" data-caixatab="' + key + '" title="' + esc(tip) + '">' + label + '</button>';
    };
    box.innerHTML =
      '<div class="cart-viewbar cart-subviewbar"><div class="cart-pills" role="group" aria-label="Caixa">' +
      pill('mov', '💳 Movimentações',
        'Aportes e retiradas registradas + o saldo do caixa') +
      pill('proj', '🔮 Projeção 90d',
        'O saldo projetado para os próximos 90 dias: recorrências agendadas + proventos com data de pagamento') +
      '</div></div>' +
      '<div id="cart-caixa-mov" class="cart-view"' +
        (tab === 'mov' ? '' : ' hidden') + '></div>' +
      '<div id="cart-caixa-proj" class="cart-view"' +
        (tab === 'proj' ? '' : ' hidden') + '></div>';
    box.querySelectorAll('[data-caixatab]').forEach(function(b) {
      b.addEventListener('click', function() {
        if (b.getAttribute('data-caixatab') === (st.caixaTab || 'mov')) return;
        st.caixaTab = b.getAttribute('data-caixatab');
        loadCaixa();
      });
    });
    var pane = $('cart-caixa-mov');
    if (!pane) return;
    var html = kpiCardsHtml(j.kpis);
    // Stash the rows for the edit modal (id → row).
    st.fundRows = {};
    (j.movements || []).forEach(function(m) { st.fundRows[m.id] = m; });
    html += '<div class="cart-sec-head"><h3>💳 Movimentações de caixa</h3>' +
      '<button class="cart-btn" data-act="fund" ' +
      'title="Registrar aporte ou retirada nesta conta">➕ Movimentação</button></div>';
    if ((j.movements || []).length) {
      html += '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Data</th><th>Tipo</th><th class="th-num">Valor</th><th>Nota</th><th></th></tr></thead><tbody>' +
        j.movements.map(function(m) {
          var cls = m.kind === 'aporte' ? 'val-pos' : 'val-neg';
          var sign = m.kind === 'aporte' ? '+' : '−';
          return '<tr>' +
            '<td>' + esc(m.date_br) + '</td>' +
            '<td>' + (m.kind === 'aporte' ? '➕ Aporte' : '➖ Retirada') + '</td>' +
            '<td class="val-val"><span class="' + cls + '">' + sign + ' ' +
              valNumHtml(m.amount_br) + '</span></td>' +
            '<td class="cart-name">' + esc(m.note || '—') + '</td>' +
            '<td><button class="cart-icon-btn" data-ef="' + esc(m.id) +
              '" title="Editar movimentação">✏️</button> ' +
              '<button class="cart-icon-btn" data-df="' + esc(m.id) +
              '" title="Excluir movimentação">🗑️</button></td></tr>';
        }).join('') + '</tbody></table></div>';
    } else {
      html += '<div class="cart-empty"><h3>Sem movimentações registradas</h3>' +
        '<p>Nenhum aporte ou retirada nesta conta — as compras são cobertas ' +
        'por <b>aportes implícitos</b> na própria data (o Retorno total ' +
        'continua certo). Registre aportes para separar o que entrou de ' +
        'fora do que o caixa rendeu.</p></div>';
    }
    if ((j.notes || []).length) {
      html += '<ul class="cart-notes-list">' +
        j.notes.map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
        '</ul>';
    }
    pane.innerHTML = html;
    if (tab === 'proj') loadCaixaProj();
  }

  // [v2.1.10] THE 🔮 PROJEÇÃO pane's own fetch + render — the 90-day
  // projected balance walk (GET /projection), the same lazy-view cadence.
  function loadCaixaProj() {
    var pane = $('cart-caixa-proj');
    if (!pane) return;
    var gen = (st.caixaProjGen = (st.caixaProjGen || 0) + 1);
    pane.innerHTML = '<span class="loading">⏳ Projetando os próximos 90 dias…</span>';
    api('GET', '/projection?scope=' + encodeURIComponent(scopeStr()))
      .then(function(res) {
        if (gen !== st.caixaProjGen) return;
        renderCaixaProj(res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' });
      })
      .catch(function(err) {
        if (gen !== st.caixaProjGen) return;
        renderCaixaProj({ _error: 'Erro: ' + err.message });
      });
  }

  function renderCaixaProj(j) {
    var pane = $('cart-caixa-proj');
    if (!pane) return;
    if (j._error) {
      pane.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
      return;
    }
    if (j.empty) {
      pane.innerHTML = '<div class="cart-empty"><h3>💡 Sem dados ainda</h3>' +
        '<p>Registre transações ou movimentações para projetar o saldo.</p></div>';
      return;
    }
    var html = kpiCardsHtml(j.kpis);
    if (j.overdraft) {
      html += '<div class="home-note">⚠️ Estouro projetado: o saldo chega a ' +
        '<b>' + valEsc(j.min_br) + '</b> em ' + esc(j.min_date_br) +
        ' — uma retirada/aporte cobre antes da data.</div>';
    }
    if ((j.events || []).length) {
      html += '<div class="cart-sec-head"><h3>🔮 Saldo projetado — 90 dias</h3></div>' +
        '<div class="cart-chart-box"><canvas id="cart-proj-chart" height="120"></canvas></div>' +
        '<div class="cart-sec-head"><h3>📅 Eventos projetados</h3></div>' +
        '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Data</th><th>Evento</th><th class="th-num">Valor</th>' +
        '<th class="th-num">Saldo após</th></tr></thead><tbody>' +
        j.events.map(function(e) {
          var cls = e.signed >= 0 ? 'val-pos' : 'val-neg';
          return '<tr>' +
            '<td>' + esc(e.date_br) + '</td>' +
            '<td class="cart-name">' + esc(e.label) + '</td>' +
            '<td class="val-val"><span class="' + cls + '">' + esc(e.signed_br) +
              '</span></td>' +
            '<td class="val-val">' + valNumHtml(e.balance_br) + '</td></tr>';
        }).join('') + '</tbody></table></div>';
    } else {
      html += '<div class="cart-empty"><h3>Nada agendado na janela</h3>' +
        '<p>Nenhuma recorrência ativa nem provento com data de pagamento nos ' +
        'próximos 90 dias — o saldo segue em ' + valEsc(j.balance_today_br) +
        '.</p></div>';
    }
    html += '<ul class="cart-notes-list">' +
      (j.notes || []).map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
      '</ul>';
    pane.innerHTML = html;
    // the chart mounts only while the pane is visible (the perf precedent)
    var cv = $('cart-proj-chart');
    if (!cv || typeof Chart === 'undefined' || !j.chart) return;
    // [v2.1.11] mistral 7 — the house destroy guard every other chart
    // wears: a Movimentações/Projeção toggle or a scope re-fetch left
    // the old instance registered (leaking its canvas + data), because
    // the pane's innerHTML swap detached the old canvas BEFORE the
    // by-id destroy could find it. Kill the stashed instance itself.
    if (st.projChart) { try { st.projChart.destroy(); } catch (e) {} }
    st.projChart = null;
    var th = chartTheme();
    var ds = (j.chart.data.datasets || [])[0] || {};
    var labels = j.chart.data.labels || [];
    st.projChart = new Chart(cv.getContext('2d'), {
      type: 'line',
      data: {
        labels: labels,
        datasets: [{
          label: 'Saldo projetado',
          data: ds.data || [],
          borderColor: '#0d9488', backgroundColor: '#0d9488',
          pointRadius: 0, tension: 0.1, spanGaps: true, fill: false,
        }],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: {
            grid: { color: th.grid }, ticks: { color: th.text, maxTicksLimit: 8,
              callback: function(v) { return fmtDate(this.getLabelForValue(v)); } },
          },
          y: { grid: { color: th.grid },
               ticks: { color: th.text,
                        callback: function(v) { return 'R$ ' + Number(v).toLocaleString('pt-BR'); } } },
        },
      },
    });
  }

  // The aporte/retirada modal — the tx modal's own pattern (account
  // select, BR date mask, cents-fill money, field errors, undo toast).
  function openFundModal(fundId) {
    st.editFund = fundId || null;
    // [v2.0.11] a recurrence edit rides this modal too — every FRESH
    // open clears it (editRecurrence re-sets it after opening).
    st.editRec = null;
    var m = $('cart-fund-modal');
    if (!m) return;
    var f = null;
    if (fundId) f = (st.fundRows || {})[fundId];
    m.querySelector('#cart-fund-title').textContent =
      f ? '✏️ Editar movimentação' : '➕ Nova movimentação de caixa';
    // Account options — same scoping rule as the tx modal.
    var accs = st.accounts || [];
    if (st.level.kind === 'account') {
      accs = accs.filter(function(a) { return a.id === st.level.id; });
    } else if (st.level.kind === 'user') {
      accs = accs.filter(function(a) { return a.user_id === st.level.id; });
    }
    var accSel = $('cart-fund-account');
    accSel.innerHTML = accs.length
      ? accs.map(function(a) {
          return '<option value="' + esc(a.id) + '">' +
            esc(a.name + (a.broker ? ' · ' + a.broker : '')) + '</option>';
        }).join('')
      : '<option value="">— crie uma conta primeiro —</option>';
    if (f) accSel.value = f.account_id;
    else if (st.level.kind === 'account') accSel.value = st.level.id;
    $('cart-fund-kind').value = f ? f.kind : 'deposit';
    $('cart-fund-date').value = f ? isoToBr(f.date) : todayBr();
    setMoney($('cart-fund-amount'), f ? f.raw_amount : null);
    $('cart-fund-note').value = f ? (f.note || '') : '';
    // [v2.0.10] The 🔁 repeat fields reset every open; edit hides the
    // block (an existing movement never becomes a rule from here).
    resetRepeatFields('cart-fund', !!f);
    fieldErrs(m, {});
    $('cart-fund-msg').textContent = '';
    m.showModal();
    if (!f) $('cart-fund-amount').focus();
  }

  function saveFund() {
    var m = $('cart-fund-modal');
    // [v2.0.10] 🔁 monthly branch — a NEW movement with "Todo mês"
    // becomes a recurrence RULE (nothing booked now; each month's
    // aporte/retirada lands on its own day).
    if (!st.editFund && $('cart-fund-repeat-mode')
        && $('cart-fund-repeat-mode').value === 'monthly') {
      return saveFundRecurrence(m);
    }
    var iso = brToIso($('cart-fund-date').value);
    var body = {
      account_id: $('cart-fund-account').value,
      kind: $('cart-fund-kind').value,
      date: iso,
      amount: parseBr($('cart-fund-amount').value),
      note: $('cart-fund-note').value,
    };
    if (body.amount === null) body.amount = $('cart-fund-amount').value;
    var call = st.editFund
      ? api('PUT', '/funds/' + st.editFund, body)
      : api('POST', '/funds', body);
    call.then(function(res) {
      if (!res.ok) {
        fieldErrs(m, res.j);
        $('cart-fund-msg').textContent = (res.j && res.j._error) || '';
        return;
      }
      m.close();
      showUndoToast(res.j && res.j.undo_label, res.j && res.j.undo_token);
      reload();
    }).catch(function() {
      $('cart-fund-msg').textContent = 'Erro de rede.';
    });
  }

  // [v2.0.10] 🔁 The movement recurrence save (the saveFund monthly
  // branch's body).
  function saveFundRecurrence(m) {
    var iso = brToIso($('cart-fund-date').value);
    if (!iso) {
      fieldErrs(m, { date: 'Data inválida — use dd/mm/aaaa (a primeira data).' });
      return;
    }
    var amount = parseBr($('cart-fund-amount').value);
    if (amount === null || amount <= 0) {
      fieldErrs(m, { amount: 'Informe um valor maior que zero.' });
      $('cart-fund-msg').textContent = 'Informe o valor do agendamento.';
      return;
    }
    var endIso = parseRepeatEnd(m, 'cart-fund');
    if (endIso === false) return;
    // [v2.0.11] ✏️ edit mode → PUT the whole rule (the server keeps
    // last_done unless the schedule moved back); else the POST create.
    // [v2.1.8] the dia-útil rule rides both bodies (PUT + POST).
    var _bdayF = $('cart-fund-repeat-bday');
    var _bdayFv = !!(_bdayF && _bdayF.checked);
    var call = st.editRec
      ? api('PUT', '/recurrences/' + encodeURIComponent(st.editRec.id), {
          kind: 'fund',
          account_id: $('cart-fund-account').value,
          fund_kind: $('cart-fund-kind').value,
          amount: amount,
          day_of_month: parseInt($('cart-fund-repeat-day').value, 10) || 0,
          start_date: iso,
          end_date: endIso || '',
          business_day: _bdayFv,
          note: $('cart-fund-note').value,
        })
      : api('POST', '/recurrences', {
          kind: 'fund',
          account_id: $('cart-fund-account').value,
          fund_kind: $('cart-fund-kind').value,
          amount: amount,
          day_of_month: parseInt($('cart-fund-repeat-day').value, 10) || 0,
          start_date: iso,
          end_date: endIso || '',
          business_day: _bdayFv,
          note: $('cart-fund-note').value,
        });
    call.then(function(res) {
      if (!res.ok) {
        fieldErrs(m, res.j);
        $('cart-fund-msg').textContent = (res.j && res.j._error) || '';
        return;
      }
      m.close();
      if (st.editRec) {
        st.editRec = null;
        st.pendingNote = { text: '🔁 Agendamento atualizado — ' +
          (res.j && res.j.recurrence || '') + '.',
          until: Date.now() + 12000 };
      } else {
        st.pendingNote = { text: '🔁 Agendamento criado — ' +
          (res.j && res.j.recurrence || '') + '.' +
          (res.j && res.j.next_dates && res.j.next_dates.length
            ? ' Próximas: ' + res.j.next_dates.join(', ') + '.' : '') +
          ' Acompanhe na aba 📅 Agenda.',
          until: Date.now() + 15000 };
      }
      reload();
      if (st.view === 'caixa') loadCaixa();
      if (st.view === 'agenda') loadAgenda();
    }).catch(function() {
      $('cart-fund-msg').textContent = 'Erro de rede.';
    });
  }

  function confirmDeleteFund(id) {
    var f = (st.fundRows || {})[id];
    askConfirm('🗑️ Excluir movimentação',
      'Excluir a movimentação de <b>' + (f ? esc(f.kind) : 'caixa') +
      ' de ' + (f ? esc(f.amount_br) : '—') + '</b>' +
      ' (' + (f ? esc(f.date_br) : '—') + ')?<br>' +
      '<span class="cart-warn-line">ℹ️ O saldo e o Retorno total são ' +
      'recalculados.</span>',
      '🗑️ Excluir', function() {
        // [v2.0.10] .catch joins (the external review's O4): a network
        // failure (server restarting, offline) used to be a silent
        // unhandled rejection — the row stayed and the delete looked
        // done. saveFund's own catch pattern copied verbatim.
        api('DELETE', '/funds/' + id).then(function(res) {
          if (!res.ok) window.alert((res.j && res.j._error) || 'Erro ao excluir.');
          else reload();
        }).catch(function() {
          window.alert('Erro de rede — a movimentação NÃO foi excluída.');
        });
      });
  }

  // ── 📅 Agenda: upcoming ex-dates + payments [v2.0.9] ──────────────────
  function loadAgenda() {
    var box = $('cart-agenda');
    if (!box) return;
    // [v2.0.10] same flight token as loadCaixa (the review's 1.10).
    var gen = (st.agendaGen = (st.agendaGen || 0) + 1);
    box.innerHTML = '<span class="loading">⏳ Montando a agenda…</span>';
    api('GET', '/agenda?scope=' + encodeURIComponent(scopeStr()))
      .then(function(res) {
        if (gen !== st.agendaGen) return;
        renderAgenda(res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' });
      })
      .catch(function(err) {
        if (gen !== st.agendaGen) return;
        renderAgenda({ _error: 'Erro: ' + err.message });
      });
  }

  // [v2.0.11] The proventos pastel badge (the user's ask: the Agenda's
  // Tipo column wears the color scheme — the same Google-Sheets set the
  // company Proventos tab wears). The palette rides the payload
  // (type_colors from skills/_colors/proventos.py); unknown keys fall
  // back to plain text.
  function provTypeBadge(j, typeKey, typeLabel) {
    var c = (j.type_colors || {})[typeKey];
    if (!c || !c.bg) return esc(typeLabel);
    return '<span class="prov-badge" style="background:' + safeColor(c.bg) +
      ';color:' + safeColor(c.color) + '" title="' + esc(typeLabel) + '">' +
      esc(typeLabel) + '</span>';
  }

  function renderAgenda(j) {
    var box = $('cart-agenda');
    if (!box) return;
    if (j._error) {
      box.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
      return;
    }
    // [v2.0.10] The 🔁 agendamentos ride the same payload — an empty
    // proventos agenda is NOT empty when rules exist (mistral's O3:
    // the no_txs copy assumed holdings; the Caixa pattern now keys
    // the empty state on BOTH being absent).
    var rules = j.recurrences || [];
    if (j.empty && !rules.length) {
      box.innerHTML = '<div class="cart-empty"><h3>💡 Sem dados ainda</h3>' +
        '<p>' + (j.empty === 'no_users' ? 'Crie um usuário e uma conta para começar.'
          : j.empty === 'no_accounts' ? 'Crie uma conta para começar.'
          : 'Registre transações para ver a agenda de proventos.') + '</p></div>';
      return;
    }
    var html = kpiCardsHtml(j.kpis);
    if ((j.rows || []).length) {
      html += '<div class="cart-sec-head"><h3>📅 Próximas datas com e pagamentos' +
        (j.rows_total > j.rows.length
          ? ' <span class="muted">(mostrando ' + j.rows.length + ' de ' +
            j.rows_total + ')</span>' : '') + '</h3></div>' +
        '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Data com</th><th>Pagamento</th><th>Ticker</th><th>Conta</th>' +
        '<th>Tipo</th><th class="th-num">Qtd</th><th class="th-num">R$/ação</th>' +
        '<th class="th-num">Líquido</th><th>Situação</th></tr></thead><tbody>' +
        j.rows.map(function(r) {
          return '<tr>' +
            '<td>' + esc(r.ex_br) + '</td>' +
            '<td><b>' + esc(r.pay_br) + '</b></td>' +
            // [v2.0.11] the ticker pill + the Tipo pastel badge (the
            // user's ask: "apply color scheme to ticker and Tipo").
            '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(r.ticker) + '">' +
              tkPillHtml(r.ticker) + '</a></td>' +
            '<td class="cart-name" title="' + esc(r.account) + '">' + esc(r.account) + '</td>' +
            '<td>' + provTypeBadge(j, r.type_key, r.type) +
              (r.source === 'ddm' ? ' <span class="cart-flag" title="Evento da agenda Dados de Mercado">🅓</span>' : '') + '</td>' +
            '<td class="val-val">' + esc(r.qty_br) + '</td>' +
            '<td class="val-val">' + esc(r.rate_br) + '</td>' +
            '<td class="val-val">' + valNumHtml(r.net_br) +
              (r.gross_br !== r.net_br
                ? ' <span class="cart-flag" title="Bruto ' + esc(r.gross_br) + ' — JCP desconta o IRRF de 15%">ℹ️</span>' : '') + '</td>' +
            '<td title="' + esc(r.status) + '">' +
              (r.firm ? '✅ Garantido' : '🔵 Estimado') + '</td></tr>';
        }).join('') + '</tbody></table></div>';
    } else {
      html += '<div class="cart-empty"><h3>Sem eventos futuros</h3>' +
        '<p>Nenhuma data de pagamento futura para os tickers que este ' +
        'escopo mantém — a agenda cresce quando as empresas anunciam.</p></div>';
    }
    // [v2.1.4] 📥 RECEBIMENTOS (the roadmap's dividend receipt
    // reconciliation, with the user's own default): everything the pay
    // date passed is RECEIVED by default ("funds went to my account")
    // — the last 30 days land here as presumed ✓; a "conferido" record
    // (the actual date + amount + the diff vs the expected) and a
    // "não recebi" mark (the row goes back to pending) are the
    // exceptions the user acts on, right on the row.
    if ((j.received || []).length) {
      html += '<div class="cart-sec-head"><h3>📥 Recebimentos' +
        ' <span class="muted">(pagamentos dos últimos 30 dias — ' +
        'presumidos recebidos; confira se quiser)</span></h3></div>' +
        '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Pagamento</th><th>Ticker</th><th>Conta</th><th>Tipo</th>' +
        '<th class="th-num">Qtd</th><th class="th-num">R$/ação</th>' +
        '<th class="th-num">Esperado</th><th>Recebido (presumido)</th><th></th>' +
        '</tr></thead><tbody>' +
        j.received.map(function(r) {
          var rc = r.receipt || null;
          var state = '';
          if (rc && rc.status === 'confirmed') {
            state = '<b class="val-pos">conferido ✓</b> ' +
              (rc.amount_br ? valNumHtml(rc.amount_br) : '') +
              (rc.date_br ? ' <span class="muted">em ' + esc(rc.date_br) + '</span>' : '') +
              (rc.diff_br && rc.diff_br !== 'R$ 0,00'
                ? ' <span class="' + (rc.diff > 0 ? 'val-pos' : 'val-neg') +
                  '" title="Recebido − esperado">(' + esc(rc.diff_br) + ')</span>'
                : '');
          } else {
            state = '<span class="muted">presumido ✓</span>';
          }
          return '<tr>' +
            '<td><b>' + esc(r.pay_br) + '</b></td>' +
            '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(r.ticker) + '">' +
              tkPillHtml(r.ticker) + '</a></td>' +
            '<td class="cart-name" title="' + valEsc(r.account) + '">' + esc(r.account) + '</td>' +
            '<td>' + provTypeBadge(j, r.type_key, r.type) + '</td>' +
            '<td class="val-val">' + esc(r.qty_br) + '</td>' +
            '<td class="val-val">' + esc(r.rate_br) + '</td>' +
            '<td class="val-val">' + valNumHtml(r.net_br) + '</td>' +
            '<td>' + state + '</td>' +
            '<td class="prov-recv-actions">' +
              '<button class="cart-icon-btn" data-prov-check="' + valEsc(r.key) +
                '" data-pay="' + valEsc(r.pay) + '" data-net="' + valEsc(r.net_br) +
                '" title="Conferir — registrar o que caiu de verdade (data + valor)">✓ conferir</button> ' +
              (rc && rc.status === 'confirmed'
                ? '<button class="cart-icon-btn" data-prov-reset="' + valEsc(r.key) +
                  '" title="Voltar a presumido (apaga a conferência)">↩ presumir</button>'
                : '') +
              ' <button class="cart-icon-btn" data-prov-missing="' + valEsc(r.key) +
                '" title="Marcar como NÃO recebido — a linha volta para a agenda como pendente">🚨 não recebi</button>' +
            '</td></tr>';
        }).join('') + '</tbody></table></div>';
    }
    // [v2.0.10] 🔁 Agendamentos — the monthly Movimentações/Transações
    // rules: next date, what lands, market/fixed price, pause/resume,
    // delete. One block, the same table look.
    // [v2.0.11] Three upgrades (mistral's O2/O3/#1): the ✏️ EDIT button
    // (the modal reopens pre-filled and PUTs — the hint's "edite na
    // aba 📅 Agenda" is finally honest), the Último column (last_done,
    // so a booking that landed is confirmable at a glance), and the
    // ⚠️ stalled state — an enabled rule whose next date is in the
    // PAST means the materializer is waiting (a market-price
    // occurrence with no close yet): it says so instead of a silent
    // "▶️ Ativo" forever.
    // [v2.0.19] The header ALWAYS renders (the user's report: "i dont
    // see anywhere The 🔍 button on the Agenda's 🔁 Agendamentos
    // automáticos header" — the old ``if (rules.length)`` gate hid the
    // whole section when the CURRENT SCOPE had no rules, and the
    // preview is STORE-WIDE); an empty list reads the honest
    // empty-state row instead.
    st.recRows = {};
    rules.forEach(function(r) { st.recRows[r.id] = r; });
    html += '<div class="cart-sec-head"><h3>🔁 Agendamentos automáticos' +
      (rules.length ? '' : ' <span class="muted">(nenhum neste escopo)</span>') +
      '</h3>' +
      // [v2.0.18] The 🔁 dry-run preview (openai #2 + deepseek F1 —
      // the user green-lit it): the next N occurrences, READ-ONLY,
      // with the projected cash + underfunded warnings.
      '<button class="cart-btn" data-rp="1" ' +
      'title="Ver as próximas execuções (nada é lançado — simulação)">🔍 Pré-visualizar</button> ' +
      '<button class="cart-btn" data-act="tx" ' +
      'title="Agendar uma transação mensal (➕ Transação → Todo mês)">➕ Transação</button> ' +
      '<button class="cart-btn" data-act="fund" ' +
      'title="Agendar um aporte/retirada mensal (➕ Movimentação → Todo mês)">➕ Movimentação</button></div>';
    if (rules.length) {
      html += '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Próxima</th><th>O que acontece</th><th>Conta</th><th>Preço</th>' +
        '<th>Até</th><th>Último</th><th>Situação</th><th></th></tr></thead><tbody>' +
        rules.map(function(r) {
          var what = r.kind === 'fund'
            ? (r.fund_kind === 'deposit' ? '➕ Aporte' : '➖ Retirada') +
              ' <b>' + valNumHtml(r.amount_br || r.amount) + '</b>'
            : (r.tx_type === 'buy' ? '✅ Compra' : '❌ Venda') +
              ' <b>' + esc(r.quantity_br || r.quantity) + '</b> ' +
              '<a href="/webui/company/' + encodeURIComponent(r.ticker) + '">' +
              tkPillHtml(r.ticker) + '</a>';
          var price = r.kind !== 'fund'
            ? (r.price_mode === 'fixed'
               ? 'fixo ' + valNumHtml(r.price_br || r.price)
               : 'mercado na data')
            : '—';
          var state = !r.enabled ? '⏸️ Pausado'
            : r.stalled
              ? '⚠️ Aguardando o preço de ' + esc(r.next_br) +
                ' — sincronize a fonte cotahist'
              : (r.active ? '▶️ Ativo' : '✅ Concluído');
          return '<tr>' +
            '<td><b>' + esc(r.next_br) + '</b></td>' +
            '<td>' + what + ' <span class="muted">(' + esc(r.day_label) + ')</span></td>' +
            '<td class="cart-name" title="' + esc(r.account) + '">' + esc(r.account) + '</td>' +
            '<td>' + price + '</td>' +
            '<td>' + (r.end_date ? esc(r.end_br || r.end_date) : '—') + '</td>' +
            '<td>' + (r.last_done_br ? esc(r.last_done_br)
                      : '<span class="muted">—</span>') + '</td>' +
            '<td>' + state + '</td>' +
            '<td><button class="cart-icon-btn" data-rt="' + esc(r.id) +
              '" title="' + (r.enabled ? 'Pausar' : 'Retomar') + '">' +
              (r.enabled ? '⏸️' : '▶️') + '</button> ' +
              '<button class="cart-icon-btn" data-re="' + esc(r.id) +
                '" title="Editar agendamento (o histórico já lançado fica)">✏️</button> '
              + '<button class="cart-icon-btn" data-rd="' + esc(r.id) +
              '" title="Excluir agendamento">🗑️</button></td></tr>';
        }).join('') + '</tbody></table></div>' +
        '<ul class="cart-notes-list"><li>ℹ️ No dia de cada agendamento o ' +
        'lançamento é registrado automaticamente (a transação pelo preço ' +
        'do mercado na data, quando "mercado na data"). Se o app estiver ' +
        'fechado, o lançamento entra na primeira abertura do dia — sempre ' +
        'datado o dia certo. O ✏️ reabre o mesmo modal PRÉ-PREENCHIDO — ' +
        'edite o dia, o valor ou o preço; o que já foi lançado fica.</li></ul>';
    } else {
      // [v2.0.19] the honest empty state — the 🔍 preview and the ➕
      // buttons stay reachable above it.
      // [v2.1.0] the preview is SCOPED now — the copy says so.
      html += '<div class="cart-empty" style="padding:14px 16px"><p>' +
        'Nenhum agendamento neste escopo — crie pelo ➕ acima (a ' +
        '🔍 Pré-visualização simula os agendamentos DESTE escopo; no ' +
        'nível geral, de todas as contas).</p></div>';
    }
    if ((j.notes || []).length) {
      html += '<ul class="cart-notes-list">' +
        j.notes.map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
        '</ul>';
    }
    box.innerHTML = html;
  }

  // [v2.0.10] 🔁 The agenda rule actions — pause/resume (PUT enabled)
  // and delete (styled confirm + DELETE).
  function toggleRecurrence(id) {
    var r = (st.recRows || {})[id];
    if (!r) return;
    api('PUT', '/recurrences/' + encodeURIComponent(id),
        { enabled: !r.enabled })
      .then(function(res) {
        if (!res.ok) window.alert((res.j && res.j._error) || 'Erro ao atualizar.');
        loadAgenda();
      })
      .catch(function() { window.alert('Erro de rede.'); });
  }

  // [v2.0.11] ✏️ Edit a 🔁 agendamento through the SAME modal the rule
  // was born from (mistral O2's feature fix): the tx/fund modal opens
  // fresh, then the RULE fills it — start date, day of month, price
  // mode, end date, note — with the repeat block on "Todo mês". Saving
  // PUTs /recurrences/{id} (the server keeps last_done unless the
  // schedule moved back); the booked history stays.
  function editRecurrence(id) {
    var r = (st.recRows || {})[id];
    if (!r) return;
    if (r.kind === 'fund') openFundModal();
    else openTxModal();
    st.editRec = r;
    var m = $(r.kind === 'fund' ? 'cart-fund-modal' : 'cart-tx-modal');
    m.querySelector(r.kind === 'fund' ? '#cart-fund-title'
                                       : '#cart-tx-title').textContent =
      '✏️ Editar agendamento';
    var prefix = r.kind === 'fund' ? 'cart-fund' : 'cart-tx';
    if (r.kind === 'fund') {
      var accF = $('cart-fund-account');
      if (accF) accF.value = r.account_id;
      $('cart-fund-kind').value = r.fund_kind || 'deposit';
      $('cart-fund-date').value = isoToBr(r.start_date);
      setMoney($('cart-fund-amount'), r.amount);
      $('cart-fund-note').value = r.note || '';
    } else {
      var accT = $('cart-tx-account');
      if (accT) accT.value = r.account_id;
      $('cart-tx-ticker').value = r.ticker || '';
      $('cart-tx-type').value = r.tx_type || 'buy';
      $('cart-tx-date').value = isoToBr(r.start_date);
      $('cart-tx-qty').value = String(r.quantity || '').replace('.', ',');
      setMoney($('cart-tx-price'),
               r.price_mode === 'fixed' ? r.price : null);
      setMoney($('cart-tx-fees'), r.fees || 0);
      $('cart-tx-note').value = r.note || '';
    }
    // The repeat block ON, "Todo mês", the rule's own day/end/price-mode.
    var mode = $(prefix + '-repeat-mode');
    if (mode) mode.value = 'monthly';
    var block = $(prefix + '-repeat');
    if (block) block.hidden = false;
    var day = $(prefix + '-repeat-day');
    if (day) day.value = String(r.day_of_month || 0);
    var endEl = $(prefix + '-repeat-end');
    if (endEl) endEl.value = r.end_date ? isoToBr(r.end_date) : '';
    // [v2.1.8] the dia-útil rule rides the edit prefill (and the field
    // shows with the rest of the monthly block).
    var bdayEl = $(prefix + '-repeat-bday');
    if (bdayEl) bdayEl.checked = !!r.business_day;
    var bdayField = $(prefix + '-repeat-bday-field');
    if (bdayField) bdayField.hidden = false;
    ['repeat-day-field', 'repeat-end-field'].forEach(function(id) {
      var el = $(prefix + '-' + id);
      if (el) el.hidden = false;
    });
    if (r.kind === 'tx') {
      var pm = $('cart-tx-repeat-price');
      if (pm) pm.value = r.price_mode || 'market';
      var pf = $('cart-tx-repeat-price-field');
      if (pf) pf.hidden = false;
      var phint = $('cart-tx-price-hint');
      if (phint) {
        phint.innerHTML = '✏️ Editando o AGENDAMENTO — nada é lançado ' +
          'agora; as próximas ocorrências usam estes dados.';
        phint.hidden = false;
      }
    }
    var hint = $(prefix + '-repeat-hint');
    if (hint) hint.hidden = false;
    fieldErrs(m, {});
    var msgEl = $(prefix + '-msg');
    if (msgEl) msgEl.textContent = '';
  }

  function confirmDeleteRecurrence(id) {
    var r = (st.recRows || {})[id];
    askConfirm('🗑️ Excluir agendamento',
      'Excluir o agendamento <b>' + (r ? esc(recDescribe(r)) : '') + '</b>?' +
      '<br><span class="cart-warn-line">ℹ️ Os lançamentos já registrados ' +
      'ficam; só os próximos deixam de acontecer.</span>',
      '🗑️ Excluir', function() {
        api('DELETE', '/recurrences/' + encodeURIComponent(id))
          .then(function(res) {
            if (!res.ok) window.alert((res.j && res.j._error) || 'Erro ao excluir.');
            else loadAgenda();
          })
          .catch(function() { window.alert('Erro de rede.'); });
      });
  }

  function recDescribe(r) {
    if (r.kind === 'fund') {
      return (r.fund_kind === 'deposit' ? 'aporte' : 'retirada') +
        ' de ' + (r.amount_br || r.amount) + ' · ' + r.account +
        ' · ' + r.day_label;
    }
    return (r.tx_type === 'buy' ? 'compra' : 'venda') + ' de ' +
      (r.quantity_br || r.quantity) + ' ' + r.ticker + ' · ' + r.account +
      ' · ' + r.day_label;
  }

  // [v2.0.18] 🔍 THE RECURRENCE DRY-RUN PREVIEW (openai #2 + deepseek F1
  // — both reviewers ranked it first; the user green-lit it this
  // round): the next N materializations, READ-ONLY — the SAME
  // occurrence-generation + ordering logic the materializer runs,
  // replayed without booking anything. Each row: the date, what lands,
  // the account, the cash impact, the projected balance after it,
  // and the ⚠️ underfunded-buy warning (a same-day buy that would take
  // the account below zero — the warning names the missing aporte,
  // exactly what the cash ledger's implicit deposit would invent).
  function openRecPreview() {
    var dlg = $('cart-recpreview-modal');
    if (!dlg || typeof dlg.showModal !== 'function') return;
    var body = $('cart-recpreview-body');
    var msg = $('cart-recpreview-msg');
    if (msg) msg.textContent = '';
    if (body) body.innerHTML = '<span class="loading">⏳ Simulando as próximas execuções…</span>';
    dlg.showModal();
    // [v2.1.0] The preview is SCOPED like the rest of the Agenda (the
    // user's report: "isnt displaying correctly per account" — it used
    // to read the whole store on every view): the modal simulates THIS
    // account's / user's rules; "all" reads everything.
    fetch('/api/webui/portfolio/recurrences/preview?n=10&scope=' +
          encodeURIComponent(scopeStr()) + '&_t=' + Date.now())
      .then(function(r) { return r.json(); })
      .then(function(j) {
        if (!body) return;
        if (!j || j._error) {
          body.innerHTML = '<div class="error">' +
            esc((j && j._error) || 'Erro ao simular.') + '</div>';
          return;
        }
        var rows = j.rows || [];
        if (!rows.length) {
          body.innerHTML = '<div class="cart-empty"><h3>Nada à frente</h3>' +
            '<p>Nenhum agendamento ativo com ocorrências futuras neste ' +
            'escopo.</p></div>';
          return;
        }
        body.innerHTML =
          '<p class="cart-muted">💡 As próximas ' + rows.length +
          ' execuções na ordem em que acontecem (aporte → venda → compra → ' +
          'retirada dentro do mesmo dia) — <b>simulação</b>: nada é lançado, ' +
          'nada muda. "Preço mercado" usa a última cotação como estimativa; ' +
          'sem cotação a execução fica ⏳ aguardando o preço — o impacto ' +
          'e o caixa projetado leem "—" (nunca R$ 0,00 inventado). ' +
          'Datas no passado são recuperações que a próxima execução ' +
          'real lança primeiro.</p>' +
          '<div class="cart-table-wrap cart-scroll-y"><table class="val-table cart-table"><thead><tr>' +
          '<th>Data</th><th>O que acontece</th><th>Conta</th>' +
          '<th class="th-num">Impacto caixa</th>' +
          '<th class="th-num">Caixa depois</th></tr></thead><tbody>' +
          rows.map(function(r) {
            var warn = r.warning
              ? '<br><span class="cart-warn-line">' + esc(r.warning) + '</span>'
              : '';
            return '<tr' + (r.warning ? ' class="cart-row-warn"' : '') + '>' +
              '<td><b>' + esc(r.date_br || r.date) + '</b></td>' +
              '<td>' + esc(r.what || '—') + warn + '</td>' +
              '<td class="cart-name" title="' + esc(r.account || '') + '">' +
                esc(r.account || '—') + '</td>' +
              '<td class="val-val">' + (r.amount_br ? valNumHtml(r.amount_br)
                : '<span class="muted">—</span>') + '</td>' +
              '<td class="val-val">' + (r.cash_after_br ? valNumHtml(r.cash_after_br)
                : '<span class="muted">—</span>') + '</td></tr>';
          }).join('') + '</tbody></table></div>';
      })
      .catch(function() {
        if (body) body.innerHTML =
          '<div class="error">Erro de rede ao simular.</div>';
      });
  }

  // ── 🏢 Eventos corporativos: a Central de eventos (v2.1.5) ───────────
  function loadEvents() {
    var box = $('cart-events');
    if (!box) return;
    // the same flight token as loadAgenda (a slow account-A response
    // can never paint account B's pane).
    var gen = (st.eventsGen = (st.eventsGen || 0) + 1);
    box.innerHTML = '<span class="loading">⏳ Montando a linha do tempo…</span>';
    api('GET', '/events?scope=' + encodeURIComponent(scopeStr()))
      .then(function(res) {
        if (gen !== st.eventsGen) return;
        renderEvents(res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' });
      })
      .catch(function(err) {
        if (gen !== st.eventsGen) return;
        renderEvents({ _error: 'Erro: ' + err.message });
      });
  }

  // [v2.1.5] THE AUDIT TABLE — one row per corporate action that
  // touched the PM: what it was (Evento + the ratio), the before →
  // after of quantidade · PM · custo total, and the cost-preservation
  // check (✓ the qty×PM invariance held · ⚠ it moved — a wrong-factor
  // entry; rights are ✓ by construction, inplit migrates the cost to
  // the target ticker so it reads "—"). The ⚠ rows wear the liq-thin
  // warm tint (the attention tint — the same reason the Liquidez
  // table's thin rows grew their own class in F5), the warnings ride
  // the ✓/⚠ cell's own tooltip.
  function renderEvents(j) {
    var box = $('cart-events');
    if (!box) return;
    if (j._error) {
      box.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
      return;
    }
    if (j.empty) {
      var msg = j.empty === 'no_users'
        ? 'Crie um usuário e uma conta para começar.'
        : j.empty === 'no_accounts' ? 'Crie uma conta para começar.'
        : j.empty === 'no_txs'
          ? 'Registre transações para ver o histórico de eventos corporativos.'
          : 'Nenhum evento corporativo registrado — os desdobramentos, ' +
            'grupamentos e bonificações que você registrar nas transações ' +
            'aparecem aqui.';
      box.innerHTML = '<div class="cart-empty"><h3>💡 Sem eventos ainda</h3>' +
        '<p>' + msg + '</p></div>' +
        ((j.notes || []).length
          ? '<ul class="cart-notes-list">' +
            j.notes.map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
            '</ul>'
          : '');
      return;
    }
    var rows = j.rows || [];
    var html = kpiCardsHtml([
      { label: 'Total de eventos', value: String(j.rows_total != null ? j.rows_total : rows.length),
        tooltip: 'Eventos corporativos no escopo — desdobramentos, ' +
                 'grupamentos, bonificações, subscritos e inplits' },
      { label: 'Com avisos', value: '⚠ ' + (j.warn_count || 0),
        tooltip: 'Eventos com ⚠ — custo total que mudou no evento, fator ' +
                 'com muitos decimais ou evento sobre posição zerada' },
    ]);
    if (rows.length) {
      html += '<div class="cart-sec-head"><h3>🏢 Linha do tempo' +
        (j.rows_total > rows.length
          ? ' <span class="muted">(mostrando ' + rows.length + ' de ' +
            j.rows_total + ')</span>' : '') + '</h3></div>' +
        '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Data</th><th>Ticker</th><th>Evento</th><th>Conta</th>' +
        '<th class="th-num" title="Quantidade antes → depois do evento">Quantidade</th>' +
        '<th class="th-num" title="Preço médio antes → depois">PM</th>' +
        '<th class="th-num" title="Custo total (qtd × PM) antes → depois — invariante em desdobramento/grupamento/bonificação">Custo total</th>' +
        '<th class="th-num" title="✓ o custo total foi preservado · ⚠ mudou (confira o fator) — passe o mouse para os avisos">✓/⚠</th>' +
        '</tr></thead><tbody>' +
        rows.map(function(r) {
          var tip = (r.warnings || []).join(' · ');
          if (r.note) tip = tip ? tip + ' · ' + r.note : r.note;
          var keepCell;
          if (r.keeps_cost === true) {
            keepCell = '<span class="val-pos" title="Custo total preservado ✓' +
              (tip ? ' · ' + valEsc(tip) : '') + '">✓</span>';
          } else if (r.keeps_cost === false) {
            keepCell = '<span class="val-neg" title="' + valEsc(tip ||
              'O custo total mudou no evento') + '">⚠ custo mudou</span>';
          } else {
            keepCell = '<span class="muted" title="' +
              valEsc(tip || 'Sem verificação — subscrito/inplit têm sua ' +
                'própria invariância') + '">—</span>';
          }
          return '<tr' + ((r.warnings || []).length ? ' class="liq-thin"' : '') + '>' +
            '<td><b>' + esc(r.date_br || r.date || '—') + '</b></td>' +
            '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(r.ticker) + '">' +
              tkPillHtml(r.ticker) + '</a></td>' +
            '<td title="' + valEsc(tip || r.action_label || '') + '">' +
              esc(r.action_label || r.action || '—') +
              (r.ratio_br ? ' <span class="muted">(' + esc(r.ratio_br) + ')</span>' : '') +
            '</td>' +
            '<td class="cart-name" title="' + esc(r.account) + '">' + esc(r.account) + '</td>' +
            '<td class="val-val">' + esc(r.qty_before_br || '—') + ' → <b>' +
              esc(r.qty_after_br || '—') + '</b></td>' +
            '<td class="val-val">' + esc(r.pm_before_br || '—') + ' → <b>' +
              esc(r.pm_after_br || '—') + '</b></td>' +
            '<td class="val-val">' + ((r.cost_before_br || r.cost_after_br)
              ? esc(r.cost_before_br || '—') + ' → <b>' + esc(r.cost_after_br || '—') + '</b>'
              : '<span class="muted">—</span>') + '</td>' +
            '<td class="val-val">' + keepCell + '</td></tr>';
        }).join('') + '</tbody></table></div>';
    }
    if ((j.notes || []).length) {
      html += '<ul class="cart-notes-list">' +
        j.notes.map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
        '</ul>';
    }
    box.innerHTML = html;
  }

  // ── 📈 Evolução: curve + TWR/XIRR vs CDI/IBOV (roadmap 4) ─────────────
  function loadPerf() {
    var box = $('cart-perf');
    if (!box) return;
    // [v2.0.14] THE REAL LEAK FIX (mistral E-B1 — the same class as
    // loadAlloc): destroy the old curve BEFORE the loading swap
    // detaches its canvas (the in-renderer cv._chart check always
    // read the FRESH canvas — undefined — so every re-render leaked
    // the previous instance).
    destroyChartsIn(box);
    // [v2.0.10] same flight token (the review's 1.10).
    var gen = (st.perfGen = (st.perfGen || 0) + 1);
    box.innerHTML = '<span class="loading">⏳ Calculando evolução…</span>';
    api('GET', '/performance?scope=' + encodeURIComponent(scopeStr()))
      .then(function(res) {
        if (gen !== st.perfGen) return;
        renderPerf(res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' });
      })
      .catch(function(err) {
        if (gen !== st.perfGen) return;
        renderPerf({ _error: 'Erro: ' + err.message });
      });
  }

  function renderPerf(j) {
    var box = $('cart-perf');
    if (!box) return;
    if (j._error) {
      box.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
      return;
    }
    if (j.empty) {
      box.innerHTML = '<div class="cart-empty"><h3>💡 Sem dados ainda</h3>' +
        '<p>Registre transações para ver a evolução do patrimônio.</p></div>';
      return;
    }
    // [v2.1.5] THE SUB-TAB BAR — the Evolução view reads in TWO passes
    // now: 📈 Curva (the old single flow — KPIs + the patrimônio × CDI
    // × IBOV × S&P 500 curve, untouched) and 🧮 Atribuição (the per-
    // ticker return split: preço + realizado + proventos, in R$ and
    // p.p. — its own lazy fetch off /attribution). The active sub-tab
    // rides st.perfTab (the st.provTab precedent); a switch re-runs
    // loadPerf so the active pane mounts while VISIBLE (Chart.js on a
    // hidden canvas is a zero-size mount — the switch back re-renders
    // anyway, the same lazy-refetch cadence every view pill uses).
    var tab = st.perfTab || 'curva';
    var pill = function(key, label, tip) {
      return '<button class="cart-pill' + (tab === key ? ' is-active' : '') +
        '" data-perftab="' + key + '" title="' + esc(tip) + '">' + label + '</button>';
    };
    box.innerHTML =
      '<div class="cart-viewbar cart-subviewbar"><div class="cart-pills" role="group" aria-label="Evolução">' +
      pill('curva', '📈 Curva',
        'O patrimônio × CDI × IBOV × S&P 500 ao longo do tempo') +
      pill('attr', '🧮 Atribuição',
        'O retorno total aberto por ativo — preço (não realizado), realizado e proventos') +
      '</div></div>' +
      '<div id="cart-perf-curva" class="cart-view"' +
        (tab === 'curva' ? '' : ' hidden') + '></div>' +
      '<div id="cart-perf-attr" class="cart-view"' +
        (tab === 'attr' ? '' : ' hidden') + '></div>';
    box.querySelectorAll('[data-perftab]').forEach(function(b) {
      b.addEventListener('click', function() {
        if (b.getAttribute('data-perftab') === (st.perfTab || 'curva')) return;
        st.perfTab = b.getAttribute('data-perftab');
        loadPerf();
      });
    });
    var curva = $('cart-perf-curva');
    var html = kpiCardsHtml(j.kpis);
    if ((j.curve || {}).labels && j.curve.labels.length > 1) {
      html += '<div class="cart-sec-head"><h3>📈 Patrimônio × CDI × IBOV × S&P 500</h3></div>' +
        '<div class="cart-chart-box"><canvas id="cart-perf-chart" height="120"></canvas></div>';
    }
    html += '<ul class="cart-notes-list">' +
      (j.notes || []).map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
      '</ul>';
    curva.innerHTML = html;
    // the Atribuição pane loads its own payload; the curva chart mounts
    // only while its pane is the visible one (below).
    if (tab === 'attr') { loadPerfAttr(); return; }

    // The curve chart — the vendored Chart.js, the page's theme colors
    // (the company pages' renderValChart conventions, simplified for a
    // line quartet; [v1.22.4] tick labels are BR months ("mar/2025" —
    // the raw ISO slice "2025-03" leaked before) and IVVB11 joins as
    // the S&P 500 (BRL) line).
    var cv = $('cart-perf-chart');
    if (!cv || typeof Chart === 'undefined') return;
    var th = chartTheme();
    var isoLabels = j.curve.labels;
    var labels = isoLabels.map(function(iso) { return fmtMonth(iso.slice(0, 7)); });
    var mk = function(label, data, color, dash) {
      return { label: label, data: data, borderColor: color,
               backgroundColor: color, borderWidth: 2, pointRadius: 0,
               pointHoverRadius: 4, tension: 0.25, fill: false,
               borderDash: dash || [] };
    };
    // [v2.1.3] THE TRIO SLIMMED (the user's ask: "i guess there is no
    // need to have both ações e patrimonio, we can remove ações, make
    // patrimonio green and IBOV - BOVA11 blue… no need to have in the
    // legends (aportes aplicados)"): the AÇÕES (preço) line is OUT (the
    // total patrimônio line tells the whole story — stocks + caixa) and
    // PATRIMÔNIO wears GREEN (#16a34a, the yield charts' own green).
    // When total and patrimonio are the same everywhere (an account
    // with no cash), the single line is "Patrimônio" — the green line
    // never disappears with the ações twin gone.
    var ds = [];
    if (j.curve.total && j.curve.total.some(function(v, i) {
          return v !== null && v !== j.curve.patrimonio[i];
        })) {
      ds.push(mk('Patrimônio total (com caixa)', j.curve.total, '#16a34a'));
    } else if (j.curve.patrimonio) {
      ds.push(mk('Patrimônio', j.curve.patrimonio, '#16a34a'));
    }
    // [v2.0.11] The benchmark lines apply the SAME aportes/retiradas
    // of the book (the growth follows the money invested and reads
    // against Patrimônio total, not against a passive first-point
    // scaling). [v2.1.3] The "(aportes aplicados)" suffix is out of
    // the legends (the user's ask) and IBOV — BOVA11 takes the BLUE
    // the patrimônio line gave up (#3b82f6).
    if (j.curve.cdi && j.curve.cdi.some(function(v) { return v !== null; })) {
      ds.push(mk('CDI', j.curve.cdi, '#f59e0b', [5, 3]));
    }
    if (j.curve.ibov && j.curve.ibov.some(function(v) { return v !== null; })) {
      ds.push(mk('IBOV — BOVA11', j.curve.ibov, '#3b82f6', [2, 3]));
    }
    if (j.curve.ivvb && j.curve.ivvb.some(function(v) { return v !== null; })) {
      ds.push(mk('S&P 500 — IVVB11', j.curve.ivvb, '#dc2626', [6, 3]));
    }
    // [v2.0.10] The leak fix (the external review round's B1): a bare
    // new Chart() on a canvas whose pane gets re-rendered (scope change,
    // tx recorded, tab switch) strands the instance — its
    // ResizeObserver, listeners and datasets live on a detached canvas
    // forever. The house pattern (canvas._chart + destroyChartsIn, the
    // waterfall's own lines) now covers BOTH carteira charts.
    if (cv._chart) { cv._chart.destroy(); cv._chart = null; }
    cv._chart = new Chart(cv, {
      type: 'line',
      data: { labels: labels, datasets: ds },
      options: {
        responsive: true, maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { labels: { color: th.text } },
          tooltip: {
            callbacks: {
              title: function(items) {
                // the full ISO date under the month tick (precision
                // the tick itself doesn't carry)
                var i = items[0].dataIndex;
                return i < isoLabels.length ? fmtDate(isoLabels[i])
                                            : items[0].label;
              },
              label: function(item) {
                return item.dataset.label + ': ' + fmtBRL(item.parsed.y);
              },
            },
          },
        },
        scales: {
          x: { ticks: { color: th.text, maxTicksLimit: 12 },
               grid: { color: th.grid } },
          y: { ticks: { color: th.text,
                        callback: function(v) { return fmtCompact(v); } },
               grid: { color: th.grid } },
        },
      },
    });
  }

  // ── [v2.1.5] 📈 Evolução → Atribuição — the per-ticker return split ───
  function loadPerfAttr() {
    var pane = $('cart-perf-attr');
    if (!pane) return;
    var gen = (st.attrGen = (st.attrGen || 0) + 1);
    var wantScope = scopeStr();
    pane.innerHTML = '<span class="loading">⏳ Calculando a atribuição…</span>';
    api('GET', '/attribution?scope=' + encodeURIComponent(wantScope))
      .then(function(res) {
        if (gen !== st.attrGen || scopeStr() !== wantScope) return;
        renderPerfAttr(res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' });
      })
      .catch(function(err) {
        if (gen !== st.attrGen || scopeStr() !== wantScope) return;
        renderPerfAttr({ _error: 'Erro: ' + err.message });
      });
  }

  function renderPerfAttr(j) {
    var pane = $('cart-perf-attr');
    if (!pane) return;
    if (j._error) {
      pane.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
      return;
    }
    if (j.empty) {
      pane.innerHTML = '<div class="cart-empty"><h3>💡 Sem dados ainda</h3>' +
        '<p>Registre transações para ver a atribuição de retorno por ativo.</p></div>';
      return;
    }
    var t = j.totals || {};
    // [v2.1.5] the totals strip — a kpi-card row with SIGNED values
    // (signedHtml reads green/red off the leading sign — the renderer
    // every signed BR string wears elsewhere); the TAXAS card is a memo
    // (already inside the PM and the realizado — never double-counted,
    // the payload's own note).
    var attrKpi = function(label, value, tip) {
      return '<div class="kpi-card"' + (tip ? ' title="' + esc(tip) + '"' : '') + '>' +
        '<div class="kpi-label"><span class="kpi-label-txt">' + esc(label) + '</span>' +
        (tip ? ' <span class="val-info">ⓘ</span>' : '') + '</div>' +
        '<div class="kpi-value">' + signedHtml(value) + '</div></div>';
    };
    var html = '<div class="cart-kpis"><div class="kpi-grid">' +
      attrKpi('Preço (não realizado)', t.price_br,
        '(Cotação − PM) × quantidade em carteira — o que ainda não foi realizado') +
      attrKpi('Realizado', t.realized_br,
        'O que as vendas já apuraram contra o PM (taxas das vendas incluídas)') +
      attrKpi('Proventos', t.prov_br,
        'O que caiu de dividendos/JCP/rendimentos (JCP já líquido do IRRF)') +
      attrKpi('Taxas (memo)', t.fees_br,
        'Linha de memória — já dentro do PM (compras) e do realizado (vendas); somar de novo seria contar duas vezes') +
      attrKpi('TOTAL', t.total_br,
        'Preço + realizado + proventos — o retorno total do livro') +
      '</div></div>';
    var rows = j.rows || [];
    if (rows.length) {
      html += '<div class="cart-sec-head"><h3>🧮 Atribuição por ativo</h3></div>' +
        '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Ticker</th>' +
        '<th class="th-num" title="Valor de mercado da posição aberta">Valor</th>' +
        '<th class="th-num" title="(Cotação − PM) × quantidade — o não realizado">Preço</th>' +
        '<th class="th-num" title="O que as vendas já apuraram contra o PM">Realizado</th>' +
        '<th class="th-num" title="Proventos recebidos (JCP já líquido do IRRF)">Proventos</th>' +
        '<th class="th-num" title="Linha de memória — já dentro do PM e do realizado">Taxas</th>' +
        '<th class="th-num" title="Preço + realizado + proventos">Total</th>' +
        '<th class="th-num" title="A fatia do retorno total do livro">% do total</th>' +
        '</tr></thead><tbody>' +
        rows.map(function(r) {
          return '<tr>' +
            '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(r.ticker) + '">' +
              tkPillHtml(r.ticker) + '</a></td>' +
            '<td class="val-val">' + (r.open && r.value_br && r.value_br !== '—'
              ? valNumHtml(r.value_br) : '<span class="muted">—</span>') + '</td>' +
            '<td class="val-val">' + signedHtml(r.price_ret_br) + '</td>' +
            '<td class="val-val">' + signedHtml(r.realized_br) + '</td>' +
            '<td class="val-val">' + (r.prov_br && r.prov_br !== '—'
              ? valNumHtml(r.prov_br) : '<span class="muted">—</span>') + '</td>' +
            '<td class="val-val"><span class="muted">' + esc(r.fees_br || '—') + '</span></td>' +
            '<td class="val-val"><b>' + signedHtml(r.total_br) + '</b></td>' +
            '<td class="val-val">' + esc(r.pp_br || '—') + '</td></tr>';
        }).join('') +
        '</tbody><tfoot><tr class="cart-total">' +
        '<td>Total</td><td></td>' +
        '<td class="val-val">' + signedHtml(t.price_br) + '</td>' +
        '<td class="val-val">' + signedHtml(t.realized_br) + '</td>' +
        '<td class="val-val">' + valNumHtml(t.prov_br) + '</td>' +
        '<td class="val-val"><span class="muted">' + esc(t.fees_br || '—') + '</span></td>' +
        '<td class="val-val"><b>' + signedHtml(t.total_br) + '</b></td>' +
        '<td></td></tr></tfoot></table></div>';
    }
    if ((j.missing_quotes || []).length) {
      html += '<p class="cart-note-line">ℹ️ Sem cotação para ' +
        esc(j.missing_quotes.join(', ')) +
        ' — o preço (não realizado) dessas linhas lê "—".</p>';
    }
    if ((j.notes || []).length) {
      html += '<ul class="cart-notes-list">' +
        j.notes.map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
        '</ul>';
    }
    pane.innerHTML = html;
  }

  // ── 🥧 Alocação: weights + HHI (roadmap 6) ────────────────────────────
  function loadAlloc() {
    var box = $('cart-alloc');
    if (!box) return;
    // [v2.0.14] THE REAL LEAK FIX (openai 2 + claude 3 + mistral E-B1,
    // all three right): destroy the old charts BEFORE the loading swap
    // detaches their canvases — the v2.0.13 destroy-by-id block lived
    // in renderAlloc, but this loader's own innerHTML swap (two lines
    // below) had already detached the old canvases by then, so
    // getElementById found nothing and the block never fired. The
    // house walker kills them while they're still attached.
    destroyChartsIn(box);
    // [v2.0.10] same flight token (the review's 1.10).
    var gen = (st.allocGen = (st.allocGen || 0) + 1);
    box.innerHTML = '<span class="loading">⏳ Calculando alocação…</span>';
    api('GET', '/allocation?scope=' + encodeURIComponent(scopeStr()))
      .then(function(res) {
        if (gen !== st.allocGen) return;
        renderAlloc(res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' });
      })
      .catch(function(err) {
        if (gen !== st.allocGen) return;
        renderAlloc({ _error: 'Erro: ' + err.message });
      });
  }

  // [v2.1.6] THE ALOCAÇÃO SUB-TABS (the user's ask: "make subtabs for
  // 🏭 Por setor · 🎯 Por ativo · 🎯 Meta · 💧 Liquidez / prazo de
  // saída" — the four sections that scrolled as one long page). The
  // pattern is the Proventos view's own (the cart-pill bar + panes;
  // st.allocTab survives re-renders). A switch re-runs loadAlloc (the
  // app's own lazy cadence — a fresh flight token per pane, and the
  // payload is server-cached): the charts of a HIDDEN pane never mount
  // (a display:none canvas can't size itself), only the active pane's
  // content is injected.
  function renderAlloc(j) {
    var box = $('cart-alloc');
    if (!box) return;
    if (j._error) {
      box.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
      return;
    }
    if (j.empty) {
      box.innerHTML = '<div class="cart-empty"><h3>💡 Sem dados ainda</h3>' +
        '<p>Registre transações para ver a alocação por setor.</p></div>';
      return;
    }
    // [v2.0.14] The v2.0.13 destroy-by-id block here was DEAD CODE in
    // the real flow (openai 2 + claude 3 + mistral E-B1): loadAlloc's
    // own loading swap had already detached the old canvases by the
    // time renderAlloc ran, so getElementById never found them. The
    // REAL fix rides the LOADER (destroyChartsIn as its first
    // statement — before the swap), and this block is retired.
    var tab = st.allocTab || 'setor';
    // [v2.1.8] THE SECTOR DRILL-DOWN — the payload is STASHED (the 🏭
    // donut/table clicks re-render CLIENT-SIDE, no refetch — the
    // st.provLast precedent) and the sector filter rides st.allocSector
    // (click a sector slice/row → the 🎯 by-asset pane + the KPIs read
    // that sector only).
    st.allocLast = j;
    var pill = function(key, label, tip) {
      return '<button class="cart-pill' + (tab === key ? ' is-active' : '') +
        '" data-alloctab="' + key + '" title="' + esc(tip) + '">' + label +
        '</button>';
    };
    var kpis = j.kpis;
    if (st.allocSector) {
      var _fk = allocSectorKpis(j, st.allocSector);
      if (_fk) kpis = _fk;
      else st.allocSector = '';   // the sector left the book — unfilter
    }
    var html = kpiCardsHtml(kpis);
    if (j.quotes_note) html += '<div class="home-note">' + esc(j.quotes_note) + '</div>';
    // [v2.0.13] the short-only book's honest line (deepseek 1): the
    // KPIs show the short exposure while both rings stay empty — the
    // note names the reason.
    if (j.short_note) html += '<div class="home-note">' + esc(j.short_note) + '</div>';
    html += '<div class="cart-viewbar cart-subviewbar"><div class="cart-pills" role="group" aria-label="Alocação">' +
      pill('setor', '🏭 Por setor',
        'O peso de cada setor (B3) no patrimônio — donut + tabela') +
      pill('ativo', '🎯 Por ativo',
        'O peso de cada ticker — donut + tabela') +
      pill('meta', '🎯 Meta',
        'Metas % por ticker + o plano de rebalanceamento (comprar/vender)') +
      pill('liq', '💧 Liquidez / prazo de saída',
        'Cada posição como % do volume negociado + os dias para sair') +
      '</div></div>';
    // the four panes — only the ACTIVE one gets its content (a hidden
    // canvas can't size itself; the switch re-renders through
    // loadAlloc).
    html += '<div id="cart-alloc-setor" class="cart-view"' +
        (tab === 'setor' ? '' : ' hidden') + '></div>' +
      '<div id="cart-alloc-ativo" class="cart-view"' +
        (tab === 'ativo' ? '' : ' hidden') + '></div>' +
      '<div id="cart-alloc-meta" class="cart-view"' +
        (tab === 'meta' ? '' : ' hidden') + '></div>' +
      '<div id="cart-alloc-liq" class="cart-view"' +
        (tab === 'liq' ? '' : ' hidden') + '></div>';
    box.innerHTML = html;
    box.querySelectorAll('[data-alloctab]').forEach(function(b) {
      b.addEventListener('click', function() {
        var want = b.getAttribute('data-alloctab');
        if (want === (st.allocTab || 'setor')) return;
        st.allocTab = want;
        // [v2.1.8] the sector filter belongs to the 🎯 by-asset pane —
        // a pill switch clears it (everything reads whole-book again).
        st.allocSector = '';
        loadAlloc();
      });
    });
    var pane = $('cart-alloc-' + tab);
    if (pane) {
      pane.innerHTML = allocPaneHtml(tab, j);
      // [v2.1.8] the drill-down wiring: 🏭 sector rows (and the ring's
      // slices, at mount below) jump to the 🎯 by-asset pane filtered
      // to that sector; the ✕ chip on the ativo pane clears it.
      pane.querySelectorAll('[data-sector]').forEach(function(tr) {
        tr.addEventListener('click', function() {
          allocSectorFilter(tr.getAttribute('data-sector') || '');
        });
      });
      var _chipX = pane.querySelector('[data-allocsec-clear]');
      if (_chipX) _chipX.addEventListener('click', function() {
        st.allocSector = '';
        renderAlloc(st.allocLast);
      });
    }

    // the active pane's own mount/wire pass (charts + meta inputs).
    if (tab === 'setor') {
      // [v2.1.8] the ring's slices filter the 🎯 pane (the donut
      // becomes a filter — click "Energia" and everything reads
      // Energia-only).
      mountAllocDonut('cart-alloc-sector-chart', j.chart, null,
                      function(label) {
                        if (label) allocSectorFilter(String(label));
                      });
    } else if (tab === 'ativo') {
      // [v2.0.13] the ativo ring names its Outros slice's contents (the
      // other_tickers tooltip — mistral D-S2).
      mountAllocDonut('cart-alloc-ticker-chart', j.chart_ticker,
                      (j.chart_ticker || {}).other_tickers || []);
    } else if (tab === 'meta') {
      // [v2.1.5] 🎯 META wiring — each input's change (Enter/blur) PUTs
      // /allocation/target ({ticker, target} — empty value ships JSON
      // null = REMOVE) and the whole view re-reads (loadAlloc — the
      // planner, the KPIs and the rings all re-derive from the one
      // store).
      pane.querySelectorAll('.meta-input').forEach(function(inp) {
        inp.addEventListener('change', function() {
          var tk = inp.getAttribute('data-meta-tk');
          var raw = String(inp.value || '').trim();
          var target = raw === '' ? null : parseFloat(raw.replace(',', '.'));
          if (target !== null && (isNaN(target) || target < 0 || target > 100)) {
            window.alert('Meta inválida — informe 0 a 100 (%).');
            return;
          }
          inp.disabled = true;
          api('PUT', '/allocation/target', { ticker: tk, target: target })
            .then(function(res) {
              if (!res.ok) {
                inp.disabled = false;
                window.alert((res.j && res.j._error) || 'Erro ao salvar a meta.');
                return;
              }
              loadAlloc();
            })
            .catch(function() {
              inp.disabled = false;
              window.alert('Erro de rede.');
            });
        });
      });
      var simBtn = pane.querySelector('[data-metasim]');
      if (simBtn) simBtn.addEventListener('click', function() {
        metaSimWhatIf(j.meta);
      });
    }
  }

  // [v2.1.8] THE SECTOR DRILL-DOWN — the user's pick ("clicking a
  // sector ring slice filters the 🎯 by-asset table and the KPIs to
  // that sector"): the 🏭 ring's slices and table rows are the filter,
  // the re-render rides the STASHED payload (no refetch), and the KPIs
  // re-derive client-side from the raw value/weight/cost/profit
  // floats the payload carries.
  function allocSectorFilter(sector) {
    if (!st.allocLast) return;
    st.allocSector = (st.allocSector === sector) ? '' : String(sector || '');
    st.allocTab = 'ativo';
    renderAlloc(st.allocLast);
  }

  function allocSectorKpis(j, sector) {
    var rows = (j.by_ticker || []).filter(function(r) {
      return r.sector === sector;
    });
    if (!rows.length) return null;
    var total = 0, wsum = 0, profit = null;
    rows.forEach(function(r) {
      if (typeof r.value === 'number') total += r.value;
      if (typeof r.weight === 'number') wsum += r.weight;
      if (typeof r.profit === 'number') profit = (profit || 0) + r.profit;
    });
    var ws = rows.map(function(r) {
      return (typeof r.weight === 'number' && r.weight > 0) ? r.weight : 0;
    }).sort(function(a, b) { return b - a; });
    var hhi = 0;
    if (wsum > 0) {
      rows.forEach(function(r) {
        var w = (typeof r.weight === 'number' && r.weight > 0) ? r.weight : 0;
        hhi += (w / wsum) * (w / wsum);
      });
      hhi *= 10000;
    }
    function pct(v) { return (v * 100).toFixed(2).replace('.', ',') + '%'; }
    return [
      { label: 'Setor', value: sector,
        tooltip: 'O filtro de setor da Alocação — clique ✕ no chip acima do 🎯 Por ativo para limpar.' },
      { label: 'Patrimônio no setor', value: fmtBRL(total),
        tooltip: 'A soma dos valores de mercado das posições do setor.' },
      { label: 'Peso no patrimônio', value: pct(wsum),
        tooltip: 'A fatia do patrimônio long que o setor representa.' },
      { label: 'Ativos', value: String(rows.length),
        tooltip: 'Os tickers do setor na carteira.' },
      { label: 'Maior posição (no setor)',
        value: ws.length && wsum > 0 ? pct(ws[0] / wsum) : '—',
        tooltip: 'O maior peso DENTRO do setor (renormalizado).' },
      { label: 'HHI (no setor)',
        value: hhi ? Math.round(hhi).toLocaleString('pt-BR') : '—',
        tooltip: 'A concentração Herfindahl-Hirschman dos pesos DENTRO do setor (10.000 = um ativo só).' },
      { label: 'Lucro no setor',
        value: profit === null ? '—'
          : signedHtml((profit > 0 ? '+' : profit < 0 ? '−' : '')
                       + fmtBRL(Math.abs(profit))),
        tooltip: 'O resultado (valor de mercado − custo) somado do setor.' },
    ];
  }

  // [v2.1.6] the ACTIVE pane's HTML (one builder per sub-tab — the
  // old single-flow sections, each its own function now).
  function allocPaneHtml(tab, j) {
    if (tab === 'setor') {
      var h = '';
      if ((j.by_sector || []).length) {
        // [v2.0.12] The user's ask: "🏭 Por setor nas its donut chart —
        // create similar to 🎯 Por ativo" — BOTH sections own a LABELED
        // doughnut now (one ring + one table per section, the same pair
        // shape): the sector ring was untitled before, so on a
        // one-sector book it read as "the Por ativo chart".
        h += '<div class="cart-alloc-row">' +
          '<div class="cart-alloc-chart"><canvas id="cart-alloc-sector-chart" height="200"></canvas></div>' +
          '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
          '<th>Setor</th><th class="th-num">Valor</th><th class="th-num">Peso</th>' +
          '<th class="th-num">Ativos</th></tr></thead><tbody>' +
          j.by_sector.map(function(s) {
            return '<tr class="cart-sector-row" data-sector="' + esc(s.sector) + '"' +
              ' title="Clique para ver só este setor no 🎯 Por ativo">' +
              '<td class="cart-sector" title="' + esc(s.tickers.join(', ')) + '">' +
              esc(s.sector) + '</td>' +
              '<td class="val-val">' + valNumHtml(s.value_br) + '</td>' +
              '<td class="val-val">' + esc(s.weight_br || '—') + '</td>' +
              '<td class="val-val">' + esc(String(s.count)) + '</td></tr>';
          }).join('') + '</tbody></table></div></div>';
      }
      return h;
    }
    if (tab === 'ativo') {
      var h2 = '';
      // [v2.1.8] the drill-down: with a sector filter active the table
      // reads that sector only + the filter chip clears it.
      var rowsAll = j.by_ticker || [];
      var rows = st.allocSector
        ? rowsAll.filter(function(r) { return r.sector === st.allocSector; })
        : rowsAll;
      if (st.allocSector) {
        h2 += '<div class="alloc-filter-chip">🏭 ' + esc(st.allocSector) +
          ' — ' + rows.length + ' de ' + rowsAll.length + ' ativos' +
          '<button type="button" data-allocsec-clear' +
          ' title="Limpar o filtro" aria-label="Limpar o filtro do setor">✕</button></div>';
      }
      if (rows.length) {
        h2 += '<div class="cart-alloc-row">' +
          '<div class="cart-alloc-chart"><canvas id="cart-alloc-ticker-chart" height="200"></canvas></div>' +
          '<div class="cart-table-wrap cart-scroll-y"><table class="val-table cart-table"><thead><tr>' +
          '<th>Ticker</th><th>Setor</th><th class="th-num">Valor</th>' +
          // [v2.0.18] mistral I-S1 — the Peso column explains its own
          // "—" on shorts at the header (a negative book carries no
          // weight: the doughnut math is long-only).
          '<th class="th-num" title="Peso: só posições compradas (positivas) entram nos pesos — um ticker só vendido a descoberto lê «—»">Peso ⓘ</th>' +
          '<th class="th-num">Lucro</th></tr></thead><tbody>' +
          rows.map(function(r) {
            return '<tr>' +
              '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(r.ticker) + '">' +
                tkPillHtml(r.ticker) + '</a></td>' +
              '<td class="cart-sector">' + esc(r.sector) + '</td>' +
              '<td class="val-val">' + valNumHtml(r.value_br) + '</td>' +
              '<td class="val-val">' + esc(r.weight_br || '—') + '</td>' +
              '<td class="val-val">' + (r.profit_br ? signedHtml(r.profit_br) : '<span class="muted">—</span>') + '</td></tr>';
          }).join('') + '</tbody></table></div></div>';
      }
      return h2;
    }
    if (tab === 'meta') {
      var meta = j.meta || null;
      if (meta && (meta.rows || []).length) {
        var mtRows = meta.rows;
        var mt = meta;   // the one-letter alias the summary line reads
        var h3 = '<div class="home-note"><b>Metas: ' + esc(mt.sum_target_br) + '</b>' +
          ' · Sem meta: ' + esc(mt.leftover_pct_br) +
          ' · Comprar ' + valNumHtml(mt.buy_total_br) +
          ' · Vender ' + valNumHtml(mt.sell_total_br) + '</div>' +
          '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
          '<th>Ticker</th>' +
          '<th class="th-num" title="O peso-alvo do ticker (0–100%). Vazio remove a meta">Meta %</th>' +
          '<th class="th-num">Atual</th>' +
          '<th class="th-num" title="Meta − peso atual (pontos percentuais)">Desvio</th>' +
          '<th class="th-num" title="O R$ para bater a meta (positivo compra, negativo vende)">Ajuste</th>' +
          '<th class="th-num" title="A quantidade aproximada na cotação de agora">Qtd aprox</th>' +
          '<th>Ação</th></tr></thead><tbody>' +
          mtRows.map(function(r) {
            var action;
            if (r.action === 'comprar') {
              action = '<span class="cart-type is-buy" title="Comprar para encostar na meta">comprar</span>';
            } else if (r.action === 'vender') {
              action = '<span class="cart-type is-sell" title="Vender para encostar na meta">vender</span>';
            } else {
              action = '<span class="muted">—</span>';
            }
            // [v2.1.6] openai 11 — a target on a ticker the book no
            // longer holds still shows (current 0%, a proposed BUY):
            // the row names itself instead of hiding from the sum.
            var unheld = r.unheld
              ? ' <span class="cart-flag" title="Sem posição hoje — a meta continua contando na soma; vazio na Meta % remove">📌</span>'
              : '';
            return '<tr' + (r.unheld ? ' class="liq-thin"' : '') + '>' +
              '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(r.ticker) + '">' +
                tkPillHtml(r.ticker) + '</a>' + unheld + '</td>' +
              '<td class="val-val"><input type="number" min="0" max="100" step="0.5" ' +
                'class="meta-input" data-meta-tk="' + esc(r.ticker) + '" inputmode="decimal" ' +
                'placeholder="—"' +
                (r.target === null || r.target === undefined
                  ? '' : ' value="' + esc(String(r.target)) + '"') +
                ' title="Edite o peso-alvo (%) e Enter/blur salva; vazio remove a meta"></td>' +
              '<td class="val-val">' + esc(r.current_br || '—') + '</td>' +
              '<td class="val-val">' + esc(r.dev_pp_br || '—') + '</td>' +
              '<td class="val-val">' + (r.delta_br && r.delta_br !== '—'
                ? signedHtml(r.delta_br) : '<span class="muted">—</span>') + '</td>' +
              '<td class="val-val">' + esc(r.qty_hint_br || '—') + '</td>' +
              '<td>' + action + '</td></tr>';
          }).join('') + '</tbody></table></div>' +
          (mt.note ? '<p class="cart-note-line">' + esc(mt.note) + '</p>' : '') +
          '<div class="cart-toolbar" style="margin-top:var(--space-3)">' +
          '<button class="cart-btn" data-metasim="1" ' +
            'title="Abrir o simulador \u201ce se\u201d com as compras/vendas propostas pré-preenchidas — informe os preços e simule (nada é lançado)">' +
            '▶ Simular no \u201ce se\u201d</button></div>';
        return h3;
      }
      // the payload carries no targets yet — the hint line invites the
      // first one right where the inputs will appear.
      return '<p class="cart-note-line">🎯 Defina a primeira meta % de um ticker acima para montar o plano de rebalanceamento.</p>';
    }
    if (tab === 'liq') {
      var liq = j.liquidity || {};
      if (!((liq.rows || []).length)) return '';
      var h4 = '';
      if (liq.note) h4 += '<div class="home-note">' + esc(liq.note) + '</div>';
      // [v2.1.4] 💧 LIQUIDEZ / PRAZO DE SAÍDA (the roadmap item): each
      // position's value as a % of the 20/60-day average traded volume
      // + the days to exit at 5/10/20% participation — the thin-B3-name
      // exit risk the weights never show. A position above 1 day of
      // volume reads ⚠️ (the exit is not a click away).
      // [v2.1.6] minimax 4 — the "negociou em N de M pregões" column
      // RENDERED at last (the service shipped it in v2.1.4 and no
      // template ever read it — a paper printing on 5 of 20 sessions
      // read the same as a liquid one), and the Vol. médio tooltips
      // name the market-session window.
      h4 += '<div class="cart-table-wrap"><table class="val-table cart-table cart-alloc-liq">' +
        '<thead><tr><th>Ticker</th>' +
        '<th class="th-num">Valor</th>' +
        '<th class="th-num" title="Em quantos dos últimos 20 pregões do MERCADO o papel negociou (dias sem volume contam como zero)">Pregões 20d</th>' +
        '<th class="th-num" title="Média do volume financeiro à vista (lote padrão + fracionário, sem direitos/recibos DIR/REC) dos últimos 20 pregões do mercado">Vol. médio 20d</th>' +
        '<th class="th-num" title="O mesmo, últimos 60 pregões">Vol. médio 60d</th>' +
        '<th class="th-num" title="O valor da posição como % do volume médio diário (20 pregões)">% do vol. 20d</th>' +
        '<th class="th-num" title="O valor da posição como % do volume médio diário (60 pregões)">% do vol. 60d</th>' +
        '<th class="th-num" title="Dias para liquidar a posição vendendo 5% do volume médio diário por pregão (janela de 20 pregões)">Dias @5%</th>' +
        '<th class="th-num" title="O mesmo, a 10% de participação">Dias @10%</th>' +
        '<th class="th-num" title="O mesmo, a 20% de participação">Dias @20%</th>' +
        '</tr></thead><tbody>' +
        liq.rows.map(function(r) {
          // [v2.1.5 · F5] the thin (risky) rows wear their OWN tint now:
          // the borrowed .ir-paid-row DIMMED them (opacity .78 — the
          // paid-IR-months language), which reads as "less important"
          // exactly where the ⚠️ asks for ATTENTION. The .liq-thin class
          // paints the warm warning tint at full opacity instead.
          return '<tr' + (r.thin ? ' class="liq-thin"' : '') + '>' +
            '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(r.ticker) + '">' +
              tkPillHtml(r.ticker) + '</a>' +
              (r.no_volume
                ? ' <span class="cart-flag" title="Sem volume no cotahist — o prazo de saída não dá para estimar">ℹ️</span>'
                : (r.thin
                  ? ' <span class="cart-flag" title="Posição acima de 1 dia de volume negociado — a saída não é imediata">⚠️</span>'
                  : '')) + '</td>' +
            '<td class="val-val">' + valNumHtml(r.value_br) + '</td>' +
            '<td class="val-val">' + (r.traded20_br
              ? '<span' + (r.traded20 < 20
                  ? ' title="Negociou em poucos pregões — o volume médio esconde semanas sem negócio"' : '') + '>' +
                esc(r.traded20_br) + '</span>'
              : '<span class="muted">—</span>') + '</td>' +
            '<td class="val-val">' + (r.vol20_br === '—' ? '<span class="muted">—</span>' : esc(r.vol20_br)) + '</td>' +
            '<td class="val-val">' + (r.vol60_br === '—' ? '<span class="muted">—</span>' : esc(r.vol60_br)) + '</td>' +
            '<td class="val-val">' + esc(r.pct20_br || '—') + '</td>' +
            '<td class="val-val">' + esc(r.pct60_br || '—') + '</td>' +
            '<td class="val-val">' + esc(r.days5_br) + '</td>' +
            '<td class="val-val"><b>' + esc(r.days10_br) + '</b></td>' +
            '<td class="val-val">' + esc(r.days20_br) + '</td>' +
            '</tr>';
        }).join('') + '</tbody></table></div>' +
        '<p class="cart-note-line">Dias = valor da posição ÷ (volume médio diário × participação) — o prazo de saída lê a janela de 20 pregões do mercado (dias sem volume contam como zero; direitos/recibos DIR/REC ficam fora).</p>';
      return h4;
    }
    return '';
  }

  // [v2.1.5] ▶ "Simular no e se" — the planner's proposed buy/sell list
  // pre-fills the what-if simulator's OWN form (the 🧪 Simular modal's
  // st.simRows, the same state renderSimForm reads — the least invasive
  // hand-off: no internal simulator plumbing is touched). Each proposed
  // row lands with ticker + operação + qtd aprox; the PRICE stays for
  // the user to fill (it is the whole point of the what-if) and the
  // modal's own msg line says so. The simulator is a MODAL, not a
  // section of this page — "scroll to it and prefill its rows" is
  // exactly what this does: opens it filled.
  function metaSimWhatIf(meta) {
    if (!meta || !(meta.rows || []).length) return;
    var rows = [];
    meta.rows.forEach(function(r) {
      if (r.action !== 'comprar' && r.action !== 'vender') return;
      if (!r.qty_hint) return;
      rows.push({
        ticker: r.ticker,
        type: r.action === 'comprar' ? 'buy' : 'sell',
        qty: String(r.qty_hint),
        price: ''
      });
    });
    if (!rows.length) {
      window.alert('Nenhum ajuste proposto — as metas já estão em linha com a carteira.');
      return;
    }
    openSimModal();          // builds the modal + one blank row…
    st.simRows = rows;       // …the plan replaces it…
    renderSimForm();          // …and re-renders the form rows.
    var msg = $('cart-sim-msg');
    if (msg) msg.textContent = 'Plano da 🎯 Meta: ' + rows.length +
      ' operação(ões) pré-preenchidas — informe o PREÇO de cada linha e simule (nada é lançado).';
  }

  // [v2.0.12] One doughnut per canvas (the v2.0.10 leak fix rides —
  // destroy the previous instance before a fresh mount).
  function mountAllocDonut(id, chart, otherTickers, onSlice) {
    var cv = $(id);
    if (!cv || !chart || !chart.labels || !chart.labels.length ||
        typeof Chart === 'undefined') return;
    var th = chartTheme();
    if (cv._chart) { cv._chart.destroy(); cv._chart = null; }
    // [v2.0.14] The Outros slice wears its OWN neutral gray (claude 4):
    // the palette wraps at 15, and a 16-slice ring (15 tickers + the
    // aggregated tail) painted Outros with the FIRST palette color —
    // the same the biggest slice wears, on the two ADJACENT ring
    // positions (last slice touches first). A fixed slate gray keeps
    // the tail visually apart from every ranked slice.
    var sliceColors = _pieColors(chart.labels.length);
    var lastLabel = chart.labels[chart.labels.length - 1] || '';
    if (/^Outros/.test(String(lastLabel)) && sliceColors.length) {
      sliceColors[sliceColors.length - 1] = '#94a3b8';
    }
    cv._chart = new Chart(cv, {
      type: 'doughnut',
      data: {
        labels: chart.labels,
        datasets: [{ data: chart.data,
                     backgroundColor: sliceColors,
                     borderWidth: 1 }],
      },
      options: {
        responsive: true, maintainAspectRatio: false, cutout: '45%',
        // [v2.1.8] an optional SLICE CLICK (the 🏭 sector ring's own
        // drill-down — the donut becomes a filter).
        onClick: (typeof onSlice === 'function') ? function(evt, elems) {
          if (elems && elems.length && chart.labels &&
              chart.labels[elems[0].index] != null) {
            onSlice(chart.labels[elems[0].index]);
          }
        } : undefined,
        plugins: {
          legend: { position: 'bottom', labels: { color: th.text,
                                                  boxWidth: 12 } },
          tooltip: { callbacks: { label: function(item) {
            // [v2.0.13] the "Outros (N)" slice lists its own contents
            // (the aggregated tail tickers ride the payload).
            var extra = '';
            if (otherTickers && otherTickers.length &&
                /^Outros \(\d+\)$/.test(item.label || '')) {
              extra = ' — ' + otherTickers.join(', ');
            }
            return item.label + ': ' + fmtBRL(item.parsed) + extra;
          } } },
        },
      },
    });
  }

  // The pages' pie palette (indexes.py's _pie_colors recipe, client side).
  function _pieColors(n) {
    var base = ['#0d9488', '#f59e0b', '#a855f7', '#16a34a', '#dc2626',
                '#0284c7', '#db2777', '#65a30d', '#7c3aed', '#ea580c',
                '#0891b2', '#ca8a04', '#9333ea', '#059669', '#be123c'];
    var out = [];
    for (var i = 0; i < n; i++) out.push(base[i % base.length]);
    return out;
  }

  // ── 🔍 position-detail drawer (roadmap 7) ─────────────────────────────
  function openPositionDetail(ticker) {
    var drawer = $('cart-drawer');
    if (!drawer) return;
    st.drawerTicker = ticker;          // [v1.22.4] refresh after edits
    drawer.hidden = false;
    drawer.classList.add('open');
    drawer.innerHTML = '<div class="cart-drawer-head"><span class="loading">' +
      '⏳ Carregando ' + esc(ticker) + '…</span></div>';
    api('GET', '/position-detail?scope=' + encodeURIComponent(scopeStr()) +
        '&ticker=' + encodeURIComponent(ticker))
      .then(function(res) {
        if (!res.ok) {
          drawer.innerHTML = '<div class="cart-drawer-head"><button class="cart-icon-btn" ' +
            'data-dclose title="Fechar">✖</button> <span class="error">' +
            esc((res.j && res.j._error) || 'Erro') + '</span></div>';
          return;
        }
        renderPositionDetail(res.j);
      });
  }

  function renderPositionDetail(j) {
    var drawer = $('cart-drawer');
    if (!drawer) return;
    var head = '<div class="cart-drawer-head">' +
      '<span class="cart-drawer-title">🔍 ' + esc(j.ticker) +
        ' <span class="muted">· ' + esc(j.name) + '</span></span>' +
      '<button class="cart-icon-btn" data-dclose title="Fechar">✖</button></div>';
    var facts = '<div class="cart-drawer-facts">' +
      '<span>Qtd: <b>' + esc(j.qty_br) + '</b></span>' +
      '<span>PM: <b>' + (j.pm_br ? esc(j.pm_br) : '—') + '</b></span>' +
      // [v2.1.10] PM ajustado + o yield sobre o custo ajustado (o
      // custo REAL após o que os proventos pagaram de volta).
      '<span title="PM − proventos recebidos ÷ quantidade — o custo real após os dividendos' +
        (j.yoc_adj_pct ? ' · Yield s/ custo ajustado: ' + valEsc(j.yoc_adj_pct) : '') +
        '">PM ajust.: <b>' + (j.pm_adj_br ? esc(j.pm_adj_br) : '—') + '</b></span>' +
      '<span>Custo: <b>' + (j.cost_br ? esc(j.cost_br) : '—') + '</b></span>' +
      '<span>Hoje: <b>' + (j.price_br ? esc(j.price_br) : '—') + '</b></span>' +
      '<span>Valor: <b>' + (j.value_br ? esc(j.value_br) : '—') + '</b></span>' +
      '<span>Lucro realizado: <b>' + signedHtml(j.realized_br) + '</b></span>' +
      (j.short ? '<span class="cart-flag-short">🚨 short aberto</span>' : '') +
      '</div>';
    var html = head + facts;
    (j.ladders || []).forEach(function(l) {
      html += '<div class="cart-sec-head"><h4>🏦 ' + esc(l.account) + '</h4></div>' +
        '<div class="cart-table-wrap cart-scroll-y"><table class="val-table cart-table">' +
        '<thead><tr><th></th><th>🗓️</th><th>Tipo</th><th class="th-num">Qtd</th>' +
        '<th class="th-num">Preço</th><th class="th-num">Taxas</th>' +
        '<th class="th-num">Qtd após</th><th class="th-num">PM após</th>' +
        '<th class="th-num">Δ realizado</th></tr></thead><tbody>' +
        l.rows.map(function(r) {
          var corp = r.type === 'corp';
          return '<tr>' +
            '<td class="cart-actions"><button class="cart-icon-btn" data-et="' +
              esc(r.id) + '" title="✏️ Editar esta transação (a gaveta fica aberta)">✏️</button></td>' +
            '<td>' + esc(fmtDate(r.date)) + (r.note ? ' ' + flagHtml('📝', r.note) : '') + '</td>' +
            '<td>' + (corp
              ? '<span class="cart-type is-corp" title="' +
                esc(CORP_NAMES[r.action] || 'Evento') + '">🔀 ' +
                esc(CORP_NAMES[r.action] || 'Evento') + '</span>'
              : '<span class="cart-type ' + (r.type === 'buy' ? 'is-buy' : 'is-sell') + '">' +
                (r.type === 'buy' ? '✅' : '❌') + '</span>') + '</td>' +
            '<td class="val-val">' + esc(corp
              ? (r.action === 'rights'
                  ? String(r.qty).replace('.', ',')
                  : (r.factor_br || '—'))
              : String(r.qty).replace('.', ',')) + '</td>' +
            '<td class="val-val">' + (corp || r.price === null ? '—' : esc(String(r.price).replace('.', ','))) + '</td>' +
            '<td class="val-val">' + (corp || !r.fees ? '—' : esc(String(r.fees).replace('.', ','))) + '</td>' +
            '<td class="val-val">' + esc(String(Math.round(r.run_qty * 10000) / 10000).replace('.', ',')) + '</td>' +
            '<td class="val-val">' + esc(String(Math.round(r.run_pm * 10000) / 10000).replace('.', ',')) + '</td>' +
            '<td class="val-val">' + (r.delta_realized ? signedHtml(
                (r.delta_realized > 0 ? '+' : '') + 'R$ ' +
                String(Math.abs(r.delta_realized)).replace('.', ','))
              : '<span class="muted">—</span>') + '</td></tr>';
        }).join('') + '</tbody></table></div>';
    });
    if ((j.proventos || []).length) {
      html += '<div class="cart-sec-head"><h4>🪙 Proventos desta posição · total ' +
        esc(j.proventos_total_br || '—') + '</h4></div>' +
        '<div class="cart-table-wrap cart-scroll-y"><table class="val-table cart-table">' +
        '<thead><tr><th>Data com</th><th>Pagamento</th><th>Tipo</th>' +
        '<th class="th-num">R$/ação</th><th class="th-num">Qtd</th>' +
        '<th class="th-num">Valor</th></tr></thead><tbody>' +
        j.proventos.map(function(p) {
          return '<tr><td>' + esc(p.ex_br) + (p.future ? ' ⏳' : '') + '</td>' +
            '<td>' + (p.pay_br ? esc(p.pay_br) : '—') + '</td>' +
            '<td>' + esc(p.type) + '</td>' +
            '<td class="val-val">' + esc(p.rate_br) + '</td>' +
            '<td class="val-val">' + esc(p.qty_br) + '</td>' +
            '<td class="val-val">' + valNumHtml(p.valor_br) + '</td></tr>';
        }).join('') + '</tbody></table></div>';
    }
    drawer.innerHTML = html;
  }

  function closeDrawer() {
    var drawer = $('cart-drawer');
    if (!drawer) return;
    drawer.classList.remove('open');
    drawer.hidden = true;
    st.drawerTicker = null;            // [v1.22.4] stop post-edit refreshes
  }

  // ── 🧪 what-if simulator (roadmap 6) ──────────────────────────────────
  function openSimModal() {
    var m = $('cart-sim-modal');
    if (!m) return;
    st.simRows = [{ ticker: '', type: 'sell', qty: '', price: '' }];
    renderSimForm();
    $('cart-sim-results').innerHTML = '';
    $('cart-sim-msg').textContent = '';
    m.showModal();
  }

  function renderSimForm() {
    var box = $('cart-sim-form');
    if (!box) return;
    var held = ((st.pos && st.pos.positions) || []).map(function(p) {
      return p.ticker;
    });
    var opts = held.map(function(tk) {
      return '<option value="' + esc(tk) + '">' + esc(tk) + '</option>';
    }).join('');
    box.innerHTML = st.simRows.map(function(r, i) {
      return '<div class="cart-sim-row">' +
        '<select class="cart-select" data-si="' + i + '" data-sf="ticker" aria-label="Ativo">' +
          '<option value="">— ativo —</option>' + opts + '</select>' +
        '<select class="cart-select" data-si="' + i + '" data-sf="type" aria-label="Operação">' +
          '<option value="sell"' + (r.type === 'sell' ? ' selected' : '') + '>❌ Vender</option>' +
          '<option value="buy"' + (r.type === 'buy' ? ' selected' : '') + '>✅ Comprar</option>' +
        '</select>' +
        '<input type="text" inputmode="decimal" placeholder="Qtd" data-si="' + i +
          '" data-sf="qty" value="' + esc(r.qty) + '" aria-label="Quantidade">' +
        '<span class="muted">@</span>' +
        '<input type="text" inputmode="decimal" placeholder="0,00" data-si="' + i +
          '" data-sf="price" value="' + esc(r.price) + '" aria-label="Preço">' +
        (st.simRows.length > 1
          ? '<button class="cart-icon-btn" data-sdel="' + i + '" title="Remover linha">✖</button>'
          : '') +
        '</div>';
    }).join('') +
    '<div class="cart-sim-actions">' +
      '<button class="cart-btn" id="cart-sim-add">➕ Operação</button>' +
      '<button class="cart-btn primary" id="cart-sim-run">🧪 Simular</button></div>';

    box.querySelectorAll('[data-sf]').forEach(function(el) {
      el.addEventListener('input', function() {
        var i = parseInt(el.getAttribute('data-si'), 10);
        var f = el.getAttribute('data-sf');
        st.simRows[i][f] = el.value;
      });
      el.addEventListener('change', function() {
        var i = parseInt(el.getAttribute('data-si'), 10);
        var f = el.getAttribute('data-sf');
        st.simRows[i][f] = el.value;
      });
    });
    box.querySelectorAll('[data-sdel]').forEach(function(b) {
      b.addEventListener('click', function() {
        st.simRows.splice(parseInt(b.getAttribute('data-sdel'), 10), 1);
        renderSimForm();
      });
    });
    $('cart-sim-add').addEventListener('click', function() {
      st.simRows.push({ ticker: '', type: 'sell', qty: '', price: '' });
      renderSimForm();
    });
    $('cart-sim-run').addEventListener('click', runSim);
  }

  function runSim() {
    var trades = [];
    for (var i = 0; i < st.simRows.length; i++) {
      var r = st.simRows[i];
      var q = parseBr(r.qty), p = parseBr(r.price);
      if (!r.ticker || q === null || p === null) continue;
      trades.push({ ticker: r.ticker, type: r.type, quantity: q, price: p });
    }
    if (!trades.length) {
      $('cart-sim-msg').textContent = 'Preencha ao menos uma operação (ativo, qtd e preço).';
      return;
    }
    $('cart-sim-results').innerHTML = '<span class="loading">⏳ Simulando…</span>';
    api('POST', '/simulate', { scope: scopeStr(), trades: trades })
      .then(function(res) {
        if (!res.ok) {
          $('cart-sim-results').innerHTML = '';
          $('cart-sim-msg').textContent = (res.j && res.j._error) || 'Erro.';
          return;
        }
        $('cart-sim-msg').textContent = '';
        renderSimResults(res.j);
      });
  }

  function renderSimResults(j) {
    var box = $('cart-sim-results');
    var html = '<div class="cart-sim-kpis">' +
      (j.kpis || []).map(function(k) {
        return '<div class="cart-sim-kpi"' + (k.tooltip ? ' title="' + esc(k.tooltip) + '"' : '') + '>' +
          '<span class="cart-stat-l">' + esc(k.label) + '</span>' +
          '<span class="cart-sim-vals">' +
            '<span class="cart-sim-before">' + (k.before ? esc(k.before) : '—') + '</span>' +
            '<span class="cart-sim-arrow">→</span>' +
            '<span class="cart-sim-after">' + (k.after ? signedHtml(k.after) : '—') + '</span>' +
          '</span></div>';
      }).join('') + '</div>';
    html += '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
      '<th>Ativo</th><th>Operação</th><th class="th-num">Qtd</th>' +
      '<th class="th-num">Preço</th><th class="th-num">Δ Lucro realizado</th>' +
      '<th class="th-num">Qtd após</th></tr></thead><tbody>' +
      (j.trades || []).map(function(t) {
        return '<tr><td class="cart-tk">' + esc(t.ticker) + '</td>' +
          '<td>' + (t.type === 'sell' ? '❌ Venda' : '✅ Compra') + '</td>' +
          '<td class="val-val">' + esc(t.qty_br) + '</td>' +
          '<td class="val-val">' + esc(t.price_br) + '</td>' +
          '<td class="val-val">' + signedHtml(t.delta_realized_br) + '</td>' +
          '<td class="val-val">' + esc(t.qty_after_br) + '</td></tr>';
      }).join('') + '</tbody></table></div>';
    html += '<ul class="cart-notes-list">' +
      (j.notes || []).map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
      '</ul>';
    box.innerHTML = html;
  }

  // ── ↩️ undo toast (roadmap 7) ─────────────────────────────────────────
  function showUndoToast(label, token) {
    var t = $('cart-toast');
    if (!t || !token) return;
    t.innerHTML = '<span class="cart-toast-label">✅ ' + esc(label) + '</span>' +
      '<button class="cart-btn cart-toast-btn" id="cart-toast-undo">↩️ Desfazer</button>';
    t.hidden = false;
    clearTimeout(st.undoTimer);
    st.undoTimer = setTimeout(function() { t.hidden = true; }, 12000);
    $('cart-toast-undo').addEventListener('click', function() {
      t.hidden = true;
      clearTimeout(st.undoTimer);
      api('POST', '/undo', { token: token }).then(function(res) {
        if (res.ok && res.j && res.j.warnings && res.j.warnings.length) {
          st.pendingNote = { text: res.j.warnings.join(' '),
                             until: Date.now() + 15000 };
        }
        if (!res.ok) {
          st.pendingNote = { text: (res.j && res.j._error) ||
            'Não foi possível desfazer — a ação expirou.',
            until: Date.now() + 15000 };
        }
        reload();
      });
    });
  }

  // ── 🔔 alertas banner (roadmap 6) ─────────────────────────────────────
  function loadAlertBanner() {
    var box = $('cart-alert-banner');
    if (!box) return;
    api('GET', '/alerts').then(function(res) {
      if (!res.ok) { box.innerHTML = ''; return; }
      var triggered = (res.j.alerts || []).filter(function(a) {
        return a.triggered === true;
      });
      if (!triggered.length) { box.innerHTML = ''; return; }
      box.innerHTML = '<div class="cart-alerts-banner">🔔 ' +
        triggered.map(function(a) {
          return '<span class="cart-alert-chip" title="Alerta: ' +
            esc(a.ticker) + (a.op === 'above' ? ' acima de ' : ' abaixo de ') +
            esc(a.price_br) + ' — cotação ' + esc(a.current || '—') +
            (a.quote_date ? ' (pregão ' + esc(fmtDate(a.quote_date)) + ')' : '') +
            '. Gerencie em ⚙️ Gerenciar → Alertas.">' +
            '<b>' + esc(a.ticker) + '</b> ' +
            (a.op === 'above' ? '≥' : '≤') + ' ' + esc(a.price_br) +
            ' <span class="muted">(agora ' + esc(a.current || '—') + ')</span></span>';
        }).join('') + '</div>';
    });
  }

  // ── BR-standard input masks ────────────────────────────────────────────
  function centsFmt(n) {
    var s = String(n);
    var dec = s.length <= 2 ? ('00' + s).slice(-2) : s.slice(-2);
    var int = s.length <= 2 ? '0' : s.slice(0, s.length - 2);
    var t = int.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
    return t + ',' + dec;
  }

  // [fix 2] Programmatic money write — sets the value AND the right
  // mask mode (edit prefill, paste): >2 decimals (penny stocks) enter
  // the explicit-decimals mode; anything else cents-fill.
  function setMoney(el, n) {
    if (n === null || n === undefined || isNaN(n)) {
      el.value = '';
      el._explicit = false;
      return;
    }
    el.value = moneyStr(n);
    el._explicit = ((el.value.split(',')[1] || '').length > 2);
  }

  function brCents(el) {
    // [fix 2] POS-style money mask, CORRECTED: digits fill from the
    // cents — typing 1·2·3·4 reads 0,01 → 0,12 → 1,23 → 12,34. The
    // fix 1 version appended AFTER its own mask comma ("0,01" + "2"
    // → "0,012" — you had to click on the 0, to keep typing). The
    // digits of the WHOLE value (mask comma stripped) re-feed
    // centsFmt on every input, so each keystroke shifts left —
    // backspace shifts right, exactly like a Brazilian POS.
    // A typed ',' (or '.') switches to EXPLICIT decimals (penny
    // stocks, 0,0432): the integer part stops shifting and digits
    // extend the decimals; deleting the comma (or clearing the field)
    // returns to the cents-fill mode.
    el.addEventListener('keydown', function(e) {
      if (e.key === ',' || e.key === '.') {
        e.preventDefault();          // never a literal '.'/second ','
        if (!el._explicit) {
          el._explicit = true;
          if (!el.value.replace(/\D/g, '')) el.value = '0,';
          // cents mode already displays a comma — the value stands
          // as-is; further digits now extend the decimals.
        }
      }
    });
    el.addEventListener('paste', function(e) {
      var txt = e.clipboardData ? e.clipboardData.getData('text') : '';
      e.preventDefault();
      setMoney(el, parseBr(txt));    // "3,65"/"3.65"/"0,0432" all land right
      updateHints();
    });
    el.addEventListener('input', function() {
      var v = el.value;
      if (el._explicit) {
        var hasComma = v.indexOf(',') >= 0;
        if (!hasComma) {             // comma removed → back to cents-fill
          el._explicit = false;
          var back = v.replace(/\D/g, '').slice(0, 11);
          el.value = back === '' ? '' : centsFmt(parseInt(back, 10));
        } else {
          var parts = v.split(',');
          var int = parts[0].replace(/\D/g, '');
          var dec = (parts[1] || '').replace(/\D/g, '').slice(0, 4);
          el.value = int + ',' + dec;
        }
      } else {
        var dd = v.replace(/\D/g, '').slice(0, 11);
        el.value = dd === '' ? '' : centsFmt(parseInt(dd, 10));
      }
      updateHints();
    });
  }

  function brQtyMask(el) {
    // Quantity: digits + ONE comma (fractional lots), max 4 decimals.
    el.addEventListener('input', function() {
      var v = el.value;
      var parts = v.split(',');
      var int = parts[0].replace(/\D/g, '');
      var dec = parts.length > 1 ? ',' + parts[1].replace(/\D/g, '').slice(0, 4) : '';
      el.value = int + dec;
      updateHints();
    });
  }

  function brDateMask(el) {
    // dd/mm/aaaa — the BR standard (the native date input follows the
    // BROWSER locale, which read as mm/dd/aaaa on en-US systems).
    el.addEventListener('input', function() {
      var dd = el.value.replace(/\D/g, '').slice(0, 8);
      el.value = dd.length > 4
        ? dd.slice(0, 2) + '/' + dd.slice(2, 4) + '/' + dd.slice(4)
        : dd.length > 2 ? dd.slice(0, 2) + '/' + dd.slice(2) : dd;
    });
  }

  function brToIso(s) {
    var m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(s || '');
    if (!m) return null;
    var d = +m[1], mo = +m[2], y = +m[3];
    var dt = new Date(y, mo - 1, d);
    if (dt.getDate() !== d || dt.getMonth() !== mo - 1) return null;
    return y + '-' + m[2] + '-' + m[1];
  }

  function isoToBr(s) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s || '');
    return m ? m[3] + '/' + m[2] + '/' + m[1] : (s || '');
  }

  function todayBr() {
    var d = new Date();
    return ('0' + d.getDate()).slice(-2) + '/' +
           ('0' + (d.getMonth() + 1)).slice(-2) + '/' + d.getFullYear();
  }

  function parseBr(v) {
    var raw = String(v === null || v === undefined ? '' : v).trim();
    // [v1.22] A paste like "3.65" / "0.0432" / "12.5" (no comma, ONE
    // dot, not a 3-digit group) is a US-style decimal: stripping the
    // dot read it as 365 (100×). Masked fields always carry a comma,
    // so typed input is unaffected; "1.234" stays PT-BR thousands.
    if (raw.indexOf(',') < 0 && /^\d+\.\d+$/.test(raw) &&
        !/^\d{1,3}\.\d{3}$/.test(raw)) {
      var dn = parseFloat(raw);
      return isNaN(dn) ? null : dn;
    }
    var s = raw.replace(/\./g, '').replace(',', '.');
    var n = parseFloat(s);
    return isNaN(n) ? null : n;
  }

  function moneyStr(v) {
    if (v === null || v === undefined) return '';
    var dec = (v > 0 && v < 1) ? 4 : 2;
    var n = Math.round(v * Math.pow(10, dec)) / Math.pow(10, dec);
    return String(n).replace('.', ',');
  }

  // ── tx modal ───────────────────────────────────────────────────────────
  function findPos(ticker) {
    if (st.level.kind !== 'account' || !st.pos || !st.pos.positions) return null;
    return st.pos.positions.filter(function(p) {
      return p.ticker === ticker;
    })[0] || null;
  }

  function updatePosCtx() {
    var box = $('cart-tx-posctx');
    if (!box) return;
    var tk = ($('cart-tx-ticker').value || '').trim().toUpperCase();
    var pos = tk ? findPos(tk) : null;
    if (!tk || !pos) { box.hidden = true; box.innerHTML = ''; return; }
    box.hidden = false;
    box.innerHTML = '📋 <b>Posição atual nesta conta:</b> ' + esc(pos.qty) + ' ' +
      esc(tk) + ' @ PM ' + (pos.pm ? esc(pos.pm) : '—') +
      ' · Lucro não realizado: ' + signedHtml(pos.profit) + ' (' + signedHtml(pos.profit_pct) + ')';
  }

  function updateHints() {
    var box = $('cart-tx-hints');
    if (!box) return;
    var hints = [];
    var type = $('cart-tx-type').value;
    var tk = ($('cart-tx-ticker').value || '').trim().toUpperCase();
    var qty = parseBr($('cart-tx-qty').value);
    var priceRaw = $('cart-tx-price').value;
    var price = priceRaw === '' ? null : parseBr(priceRaw);
    if (type === 'corp') {
      // [v1.22.3] corp hints: the factor's plain-language meaning +
      // the fraction warning (B3 pays fractions in cash).
      // [v1.22.4] with no event selected yet, the only hint is the
      // nudge (the instructions block below carries the detail).
      // [v1.28.5] inplit/rights carry their own hints — the two new
      // events have a different story than the plain re-base.
      var action = $('cart-tx-action').value;
      if (!action) {
        hints.push('🔀 <b>Selecione o tipo de evento</b> acima ' +
          '(desdobramento, grupamento, bonificação, inplit ou direitos ' +
          'de subscrição).');
        box.innerHTML = hints.join('<br>');
        box.hidden = !hints.length;
        return;
      }
      if (action === 'rights') {
        var rq = parseBr($('cart-tx-qty').value);
        if (tk && rq !== null && rq > 0) {
          hints.push('🔔 <b>Direitos de subscrição:</b> ' + esc(String(rq).replace('.', ',')) +
            ' ' + esc(tk) + ' entram <b>de graça</b> (PM R$ 0,00).');
          hints.push('💡 Vender ao preço de mercado realiza 100% do valor ' +
            '(o custo é zero). Se <b>vencerem sem valor</b>, registre a ' +
            'venda a <b>R$ 0,00</b> — zerada, sem lucro ou perda. Para ' +
            '<b>exercer</b>: venda os direitos a R$ 0,00 e registre a ' +
            'compra das ações novas pelo preço de emissão.');
        } else {
          hints.push('🔔 <b>Direitos de subscrição:</b> informe o ticker ' +
            'do direito (ex.: RAIZ1) e a quantidade recebida.');
        }
        box.innerHTML = hints.join('<br>');
        box.hidden = !hints.length;
        return;
      }
      var f = parseBr($('cart-tx-factor').value);
      if (action === 'inplit') {
        var nt = ($('cart-tx-newticker').value || '').trim().toUpperCase();
        if (tk && f !== null && Math.abs(f - 1) > 1e-9 && nt) {
          hints.push('🔀 <b>Inplit ' + esc(tk) + ' → ' + esc(nt) + ':</b> a ' +
            'quantidade multiplica por <b>' + esc(String(f).replace('.', ',')) +
            '</b>, o PM divide pelo mesmo fator e a posição <b>migra</b> ' +
            'para o novo ticker — o custo total e o patrimônio não mudam.');
          var posI = findPos(tk);
          if (posI && posI.raw_qty) {
            var afterI = posI.raw_qty * f;
            var pmRaw = parseBr(posI.pm || '');
            hints.push('ℹ️ Posição de ' + esc(posI.qty) + ' ' + esc(tk) +
              ' → <b>' + esc(String(Math.round(afterI * 10000) / 10000).replace('.', ',')) +
              '</b> ' + esc(nt) +
              (pmRaw !== null
                ? ' · PM ' + esc(posI.pm) + ' → <b>' +
                  esc(String(Math.round((pmRaw / f) * 10000) / 10000).replace('.', ',')) + '</b>'
                : '') + '.');
            if (!Number.isInteger(Math.round(afterI * 1e6) / 1e6)) {
              hints.push('⚠️ <b>Frações:</b> a B3 liquida frações em dinheiro — ' +
                'se você recebeu o dinheiro, registre uma venda da fração.');
            }
          }
        } else if (tk && f !== null && Math.abs(f - 1) <= 1e-9 && nt) {
          hints.push('🔀 <b>Renomeação ' + esc(tk) + ' → ' + esc(nt) +
            ':</b> fator 1 — a posição migra com a mesma quantidade e PM.');
        }
        box.innerHTML = hints.join('<br>');
        box.hidden = !hints.length;
        return;
      }
      if (tk && f !== null && Math.abs(f - 1) > 1e-9) {
        hints.push('🔀 <b>' + esc(CORP_NAMES[action] || 'Evento') +
          ':</b> a quantidade multiplica por <b>' + esc(String(f).replace('.', ',')) +
          '</b> e o PM divide pelo mesmo fator — o custo total não muda.');
        var pos0 = findPos(tk);
        if (pos0 && pos0.raw_qty) {
          var after = pos0.raw_qty * f;
          hints.push('ℹ️ Posição de ' + esc(pos0.qty) + ' → <b>' +
            esc(String(Math.round(after * 10000) / 10000).replace('.', ',')) +
            '</b> ' + esc(tk) + '.');
          if (!Number.isInteger(Math.round(after * 1e6) / 1e6)) {
            hints.push('⚠️ <b>Frações:</b> a B3 liquida frações em dinheiro — ' +
              'se você recebeu o dinheiro, registre uma venda da fração.');
          }
        }
      }
      box.innerHTML = hints.join('<br>');
      box.hidden = !hints.length;
      return;
    }
    if (type === 'sell' && qty !== null && tk) {
      var pos = findPos(tk);
      var cur = pos ? (pos.raw_qty || 0) : 0;
      if (qty > cur + 1e-9) {
        var rest = Math.round((cur - qty) * 10000) / 10000;
        hints.push('🚨 <b>Venda a descoberto (short):</b> a posição de ' +
          esc(pos ? String(pos.qty) : '0') + ' ficará em ' + esc(String(rest)) +
          ' ' + esc(tk) + '.');
      }
    }
    if (price === 0) {
      // [v1.22] Sell at R$ 0,00 was refused by the server — say it
      // here too (bonificação is a BUY at 0).
      // [v1.28.5] …except on a zero-cost position: the worthless-rights
      // expiry is now legal (PM 0 → zero realized, the position just
      // leaves). The hint says when it applies.
      hints.push(type === 'sell'
        ? '💡 <b>Venda a R$ 0,00</b> — só é válida quando o preço médio ' +
          'é R$ 0,00 (direitos de subscrição vencidos sem valor); em ' +
          'posição com custo o servidor recusa (evita a perda fantasma). ' +
          'Bonificações se registram como COMPRA a R$ 0,00.'
        : '⚠️ <b>Preço R$ 0,00 — bonificação?</b> Os ativos entram ' +
          'sem custo no preço médio.');
    }
    box.innerHTML = hints.join('<br>');
    box.hidden = !hints.length;
  }

  function findTxRow(id) {
    // [v1.22.3] The tx may live on ANY ledger page now — check the
    // seeded rows and the paged rows before giving up.
    var pools = [((st.pos && st.pos.txs) || []), (st.txRows || [])];
    for (var i = 0; i < pools.length; i++) {
      for (var k = 0; k < pools[i].length; k++) {
        if (pools[i][k].id === id) return pools[i][k];
      }
    }
    return null;
  }

  function openTxModal(txId, prefill) {
    st.editTx = txId || null;
    // [v2.0.11] a recurrence edit rides this modal too — every FRESH
    // open clears it (editRecurrence re-sets it after opening).
    st.editRec = null;
    prefill = prefill || {};
    var m = $('cart-tx-modal');
    var tx = null;
    if (txId) tx = findTxRow(txId);
    m.querySelector('#cart-tx-title').textContent =
      tx ? '✏️ Editar transação' : '➕ Nova transação';
    // Account options — RELATIVE to where you are: inside an account,
    // just that account; inside a user, their accounts grouped.
    var groups = {};
    var accs = st.accounts || [];
    if (st.level.kind === 'account') {
      accs = accs.filter(function(a) { return a.id === st.level.id; });
    } else if (st.level.kind === 'user') {
      accs = accs.filter(function(a) { return a.user_id === st.level.id; });
    }
    accs.forEach(function(a) {
      var g = a.user_name || a.user_id;
      (groups[g] = groups[g] || []).push(a);
    });
    var html = '';
    Object.keys(groups).forEach(function(g) {
      html += '<optgroup label="' + esc(g) + '">';
      groups[g].forEach(function(a) {
        html += '<option value="' + esc(a.id) + '">' +
          esc(a.name + (a.broker ? ' · ' + a.broker : '')) + '</option>';
      });
      html += '</optgroup>';
    });
    var accSel = $('cart-tx-account');
    accSel.innerHTML = st.accounts.length && html
      ? html : '<option value="">— crie uma conta primeiro —</option>';
    var preferred = tx ? tx.account_id
      : (prefill.account_id ||
         (st.level.kind === 'account' ? st.level.id : null));
    if (preferred) accSel.value = preferred;
    $('cart-tx-ticker').value = tx ? tx.ticker : (prefill.ticker || '');
    $('cart-tx-type').value = tx ? tx.type : (prefill.type || 'buy');
    $('cart-tx-date').value = tx ? isoToBr(tx.date_iso) : todayBr();
    var prefQty = prefill.qty;
    $('cart-tx-qty').value = tx && tx.type !== 'corp'
      ? String(tx.quantity).replace('.', ',')
      : (prefQty !== undefined && prefQty !== '' && prefQty !== null
          ? String(prefQty).replace('.', ',') : '');
    // [v1.22.3] Corporate action fields — prefills from the tx (edit);
    // [v1.22.4] NEW corp txs start with NOTHING selected (the
    // placeholder option) and an empty factor — the flow is: pick the
    // event, then the factor (the instructions block under the fields
    // spells out each one).
    // [v1.28.5] rights edits prefill the QUANTITY (its own story);
    // inplit edits prefill factor + NOVO TICKER.
    var isCorp = (tx ? tx.type : $('cart-tx-type').value) === 'corp';
    var isCorpTx = !!(tx && tx.type === 'corp');
    $('cart-tx-action').value = isCorpTx ? (tx.action || '') : '';
    $('cart-tx-factor').value = isCorpTx && tx.action !== 'rights'
      ? String(tx.factor || '').replace('.', ',') : '';
    var ntEl = $('cart-tx-newticker');
    if (ntEl) ntEl.value = isCorpTx && tx.action === 'inplit'
      ? (tx.new_ticker || '') : '';
    if (isCorpTx && tx.action === 'rights') {
      $('cart-tx-qty').value = String(tx.quantity || '').replace('.', ',');
    }
    // [fix 2] setMoney also primes the mask mode (a 4-decimal PM edit
    // opens in explicit mode; a fresh form starts in cents-fill).
    setMoney($('cart-tx-price'), tx && tx.type !== 'corp' ? tx.raw_price : null);
    setMoney($('cart-tx-fees'), tx && tx.type !== 'corp' ? (tx.raw_fees || 0) : null);
    $('cart-tx-note').value = tx ? (tx.note || '') : '';
    toggleCorpFields(isCorp);
    // [v2.0.10] The 🔁 repeat fields + the price-hint line reset every
    // open: the block only shows on a NEW buy/sell (edit keeps it
    // hidden — an existing tx never becomes a rule from here).
    resetRepeatFields('cart-tx', !!tx || isCorp);
    var phint = $('cart-tx-price-hint');
    if (phint) { phint.hidden = true; phint.innerHTML = ''; }
    fieldErrs(m, {});
    $('cart-tx-msg').textContent = '';
    updatePosCtx();
    updateHints();
    m.showModal();
    if (!tx && !prefill.ticker) $('cart-tx-ticker').focus();
  }

  // [v2.0.10] The 🔁 repeat reset — mode Não, the day defaulting to the
  // form date's own day, end empty, hint hidden; the whole block hides
  // on edit (and corp mode hides it via toggleCorpFields).
  function resetRepeatFields(prefix, hide) {
    var mode = $(prefix + '-repeat-mode');
    if (mode) mode.value = '';
    var day = $(prefix + '-repeat-day');
    if (day) {
      var iso = brToIso($(prefix + '-date').value);
      var dom = iso ? parseInt(iso.slice(8, 10), 10) : 0;
      day.value = String(dom >= 1 && dom <= 31 ? dom : 1);
    }
    var end = $(prefix + '-repeat-end');
    if (end) end.value = '';
    ['repeat-day-field', 'repeat-price-field', 'repeat-end-field']
      .forEach(function(id) {
        var el = $(prefix + '-' + id);
        if (el) el.hidden = true;
      });
    var hint = $(prefix + '-repeat-hint');
    if (hint) hint.hidden = true;
    var block = $(prefix + '-repeat');
    if (block) block.hidden = !!hide;
  }

  // [v1.22.3] corp mode: the action select + factor (with quick
  // presets) show. Nothing is traded — only the quantity/PM re-base.
  // [v1.22.4] The money/qty fields stayed visible, LOCKED at 0.
  // [v1.28.5] …now they're HIDDEN (with five corp actions the money
  // fields carry no meaning in corp mode — "só o tipo de evento e o
  // fator"). The one exception: DIREITOS DE SUBSCRIÇÃO, whose story
  // IS a quantity — the qty field shows for it, labelled "Quantidade
  // de direitos" and EDITABLE. INPLIT adds the NOVO TICKER field.
  // Leaving corp mode restores the fields (empty, unlocked).
  var _qtyLabelOrig = null;
  function toggleCorpFields(isCorp) {
    var action = $('cart-tx-action').value;
    var rightsQty = isCorp && action === 'rights';
    ['cart-tx-qty', 'cart-tx-price', 'cart-tx-fees'].forEach(function(id) {
      var el = $(id);
      if (!el) return;
      var fld = el.closest('.cart-field');
      var show = !isCorp || (id === 'cart-tx-qty' && rightsQty);
      if (fld) fld.style.display = show ? '' : 'none';
      if (isCorp) {
        var locked = !(id === 'cart-tx-qty' && rightsQty);
        el.disabled = locked;
        if (locked) el.setAttribute('aria-readonly', 'true');
        else el.removeAttribute('aria-readonly');
        if (fld) fld.classList.toggle('cart-field-locked', locked);
      } else {
        el.disabled = false;
        el.removeAttribute('aria-readonly');
        if (fld) fld.classList.remove('cart-field-locked');
        // Only reset when they still carry the locked zeros — a fresh
        // buy form opened straight away keeps its empty cents-fill.
        if (el.value === '0' || el.value === '0,00') {
          if (id === 'cart-tx-qty') el.value = '';
          else setMoney(el, null);
        }
      }
    });
    // the qty label reads "Quantidade de direitos" in rights mode
    var ql = $('cart-tx-qty-label');
    if (ql) {
      if (_qtyLabelOrig === null) _qtyLabelOrig = ql.textContent;
      ql.textContent = rightsQty ? '🔔 Quantidade de direitos' : _qtyLabelOrig;
    }
    var corp = $('cart-tx-corp');
    if (corp) corp.hidden = !isCorp;
    // [v2.0.10] the 🔁 repeat block is a buy/sell thing — corp events
    // never repeat.
    var rep = $('cart-tx-repeat');
    if (rep) rep.hidden = isCorp;
    var ph = $('cart-tx-price-hint');
    if (ph && isCorp) ph.hidden = true;
    corpActionFields();
  }

  // [v1.28.5] Per-action corp visibility: the FATOR lives for
  // split/group/bonus/inplit; the NOVO TICKER only for inplit (rights
  // carries the quantity instead — see toggleCorpFields).
  function corpActionFields() {
    var action = $('cart-tx-action').value || '';
    var ff = $('cart-tx-factor-field');
    var nf = $('cart-tx-newticker-field');
    if (ff) ff.style.display = action === 'rights' ? 'none' : '';
    if (nf) nf.style.display = action === 'inplit' ? '' : 'none';
  }

  function corpFactorFor(action, raw) {
    // Presets translate the plain-language proportion into the factor
    // the engine multiplies the quantity by (and divides the PM).
    var v = parseBr(raw);
    if (v !== null) return v;
    return action === 'group' ? 0.5 : 2;
  }

  // ── user / account modals ──────────────────────────────────────────────
  function openUserModal(id) {
    st.editUser = id || null;
    var m = $('cart-user-modal');
    var u = id ? userById(id) : null;
    m.querySelector('#cart-user-title').textContent =
      u ? '✏️ Editar usuário' : '👤 Novo usuário';
    $('cart-user-name').value = u ? u.name : '';
    fieldErrs(m, {});
    $('cart-user-msg').textContent = '';
    m.showModal();
    $('cart-user-name').focus();
  }

  function openAccountModal(id) {
    st.editAccount = id || null;
    var m = $('cart-account-modal');
    var a = id ? stAccount(id) : null;
    m.querySelector('#cart-account-title').textContent =
      a ? '✏️ Editar conta' : '🏦 Nova conta';
    var uSel = $('cart-account-user');
    var users = st.users || [];
    if (st.level.kind === 'user') {          // relative: this user preselected
      users = users.filter(function(u) { return u.id === st.level.id; });
    }
    uSel.innerHTML = users.map(function(u) {
      return '<option value="' + esc(u.id) + '">' + esc(u.name) + '</option>';
    }).join('');
    if (!users.length) {
      uSel.innerHTML = '<option value="">— crie um usuário primeiro —</option>';
    }
    var uid = a ? a.user_id
      : (st.level.kind === 'user' ? st.level.id : null);
    if (uid) uSel.value = uid;
    $('cart-account-name').value = a ? a.name : '';
    $('cart-account-broker').value = a ? (a.broker || '') : '';
    $('cart-account-watch').checked = a ? !!a.watch : false;
    fieldErrs(m, {});
    $('cart-account-msg').textContent = '';
    m.showModal();
    $('cart-account-name').focus();
  }

  // ── saves ──────────────────────────────────────────────────────────────
  function saveUser() {
    var m = $('cart-user-modal');
    var body = { name: $('cart-user-name').value };
    var call = st.editUser
      ? api('PUT', '/users/' + st.editUser, body)
      : api('POST', '/users', body);
    call.then(function(res) {
      if (!res.ok) {
        fieldErrs(m, res.j);
        $('cart-user-msg').textContent = (res.j && res.j._error) || '';
        return;
      }
      m.close();
      reload();
    }).catch(function() {
      $('cart-user-msg').textContent = 'Erro de rede.';
    });
  }

  function saveAccount() {
    var m = $('cart-account-modal');
    var body = {
      user_id: $('cart-account-user').value,
      name: $('cart-account-name').value,
      broker: $('cart-account-broker').value,
      watch: $('cart-account-watch').checked,
    };
    var call = st.editAccount
      ? api('PUT', '/accounts/' + st.editAccount, body)
      : api('POST', '/accounts', body);
    call.then(function(res) {
      if (!res.ok) {
        fieldErrs(m, res.j);
        $('cart-account-msg').textContent = (res.j && res.j._error) || '';
        return;
      }
      m.close();
      reload();
    }).catch(function() {
      $('cart-account-msg').textContent = 'Erro de rede.';
    });
  }

  function saveTx() {
    var m = $('cart-tx-modal');
    // [v2.0.10] 🔁 monthly branch — a NEW tx with "Todo mês" becomes a
    // recurrence RULE (no tx now; the materializer books each month on
    // its day). The normal one-off flow stays untouched below.
    if (!st.editTx && $('cart-tx-repeat-mode')
        && $('cart-tx-repeat-mode').value === 'monthly') {
      return saveTxRecurrence(m);
    }
    var iso = brToIso($('cart-tx-date').value);
    if (!iso) {
      fieldErrs(m, { date: 'Data inválida — use dd/mm/aaaa.' });
      return;
    }
    var type = $('cart-tx-type').value;
    var body = {
      account_id: $('cart-tx-account').value,
      ticker: $('cart-tx-ticker').value,
      type: type,
      date: iso,
      note: $('cart-tx-note').value,
    };
    if (type === 'corp') {
      // [v1.22.3] Corporate action: no money fields — action + factor.
      // [v1.22.4] The event must be chosen (the placeholder option is
      // not one) — caught here AND on the server.
      // [v1.28.5] rights carries the QUANTITY (the rights received);
      // inplit carries factor + NOVO TICKER.
      var action = $('cart-tx-action').value;
      if (!action) {
        fieldErrs(m, { action: 'Selecione o tipo de evento — desdobramento, ' +
                             'grupamento, bonificação, inplit ou direitos.' });
        $('cart-tx-msg').textContent = 'Selecione o tipo de evento.';
        return;
      }
      body.action = action;
      if (action === 'rights') {
        var rqv = parseBr($('cart-tx-qty').value);
        if (rqv === null || rqv <= 0) {
          fieldErrs(m, { quantity: 'Informe a quantidade de direitos recebida.' });
          $('cart-tx-msg').textContent = 'Informe a quantidade de direitos.';
          return;
        }
        body.quantity = rqv;
      } else {
        body.factor = parseBr($('cart-tx-factor').value);
        if (action === 'inplit') {
          var ntv = ($('cart-tx-newticker').value || '').trim().toUpperCase();
          if (!ntv) {
            fieldErrs(m, { new_ticker: 'Informe o novo ticker (o código ' +
                                      'pós-evento, ex: RAIZ55).' });
            $('cart-tx-msg').textContent = 'Informe o novo ticker.';
            return;
          }
          body.new_ticker = ntv;
        }
      }
    } else {
      var qv = parseBr($('cart-tx-qty').value);
      var pv = parseBr($('cart-tx-price').value);
      var fv = parseBr($('cart-tx-fees').value);
      body.quantity = qv === null ? $('cart-tx-qty').value : qv;
      body.price = pv === null ? $('cart-tx-price').value : pv;
      body.fees = fv === null ? '' : fv;
    }
    var call = st.editTx
      ? api('PUT', '/txs/' + st.editTx, body)
      : api('POST', '/txs', body);
    call.then(function(res) {
      if (!res.ok) {
        fieldErrs(m, res.j);
        $('cart-tx-msg').textContent = (res.j && res.j._error) || '';
        return;
      }
      // [v1.22] Edit left shorts open? Show the server's warning.
      if (res.j && res.j.warnings && res.j.warnings.length) {
        st.pendingNote = { text: res.j.warnings.join(' '),
                           until: Date.now() + 15000 };
      }
      m.close();
      // [v1.22.3] ↩️ undo toast — the mutation response carries the
      // token; 12s to regret.
      showUndoToast(res.j && res.j.undo_label, res.j && res.j.undo_token);
      reload();
      // [v1.22.4] The drawer (if open on this ticker) shows the edit —
      // refresh its ladder instead of serving stale numbers.
      if (st.drawerTicker) openPositionDetail(st.drawerTicker);
    }).catch(function() {
      $('cart-tx-msg').textContent = 'Erro de rede.';
    });
  }

  // [v2.0.10] 🔁 The tx recurrence save — the monthly branch's body
  // (saveTx routes here when "Todo mês" is picked on a NEW tx).
  function saveTxRecurrence(m) {
    var iso = brToIso($('cart-tx-date').value);
    if (!iso) {
      fieldErrs(m, { date: 'Data inválida — use dd/mm/aaaa (a primeira data).' });
      return;
    }
    var type = $('cart-tx-type').value;
    if (type === 'corp') {
      fieldErrs(m, { type: 'Eventos corporativos não se repetem — registre um por vez.' });
      return;
    }
    var qv = parseBr($('cart-tx-qty').value);
    if (qv === null || qv <= 0) {
      fieldErrs(m, { quantity: 'Informe a quantidade.' });
      $('cart-tx-msg').textContent = 'Informe a quantidade.';
      return;
    }
    var pmode = $('cart-tx-repeat-price')
      ? $('cart-tx-repeat-price').value : 'market';
    var pv = parseBr($('cart-tx-price').value);
    if (pmode === 'fixed' && (pv === null || pv <= 0)) {
      fieldErrs(m, { price: 'Informe o preço fixo (maior que zero).' });
      $('cart-tx-msg').textContent = 'Informe o preço fixo do agendamento.';
      return;
    }
    var fv = parseBr($('cart-tx-fees').value);
    var endIso = parseRepeatEnd(m, 'cart-tx');
    if (endIso === false) return;
    // [v2.0.11] ✏️ edit mode → PUT the whole rule; else the POST create
    // (both carry the same body; the server keeps last_done unless the
    // schedule moved back).
    // [v2.1.8] the dia-útil rule rides the body (the server's
    // business_day flag — see run_recurrences).
    var _bdayEl = $('cart-tx-repeat-bday');
    var body = {
      kind: 'tx',
      account_id: $('cart-tx-account').value,
      ticker: ($('cart-tx-ticker').value || '').trim().toUpperCase(),
      tx_type: type,
      quantity: qv,
      price_mode: pmode,
      price: pmode === 'fixed' ? pv : null,
      fees: fv === null ? 0 : fv,
      day_of_month: parseInt($('cart-tx-repeat-day').value, 10) || 0,
      start_date: iso,
      end_date: endIso || '',
      business_day: !!(_bdayEl && _bdayEl.checked),
      note: $('cart-tx-note').value,
    };
    var call = st.editRec
      ? api('PUT', '/recurrences/' + encodeURIComponent(st.editRec.id), body)
      : api('POST', '/recurrences', body);
    call.then(function(res) {
      if (!res.ok) {
        fieldErrs(m, res.j);
        $('cart-tx-msg').textContent = (res.j && res.j._error) || '';
        return;
      }
      m.close();
      if (st.editRec) {
        st.editRec = null;
        st.pendingNote = { text: '🔁 Agendamento atualizado — ' +
          (res.j && res.j.recurrence || '') + '.',
          until: Date.now() + 12000 };
      } else {
        st.pendingNote = { text: '🔁 Agendamento criado — ' +
          (res.j && res.j.recurrence || '') + '.' +
          (res.j && res.j.next_dates && res.j.next_dates.length
            ? ' Próximas: ' + res.j.next_dates.join(', ') + '.' : '') +
          ' Acompanhe na aba 📅 Agenda.',
          until: Date.now() + 15000 };
      }
      reload();
      if (st.view === 'agenda') loadAgenda();
    }).catch(function() {
      $('cart-tx-msg').textContent = 'Erro de rede.';
    });
  }

  // The optional "Até" end date — '' when blank, ISO when valid, false
  // (with the field error set) when malformed.
  function parseRepeatEnd(m, prefix) {
    var raw = $(prefix + '-repeat-end') ? $(prefix + '-repeat-end').value : '';
    if (!raw || !raw.replace(/\D/g, '')) return '';
    var iso = brToIso(raw);
    if (!iso) {
      fieldErrs(m, { repeat_end: 'Data final inválida — use dd/mm/aaaa.' });
      return false;
    }
    return iso;
  }

  // ── deletes / watch toggle ─────────────────────────────────────────────
  // [fix 2] ALL destructive ops go through the styled 🗑️ confirmation
  // (dead-center <dialog>, same language as the other modals — the
  // window.confirm popup is gone) and spell out the blast radius.
  var confirmAction = null;

  function askConfirm(title, textHtml, okLabel, cb) {
    var m = $('cart-confirm-modal');
    if (!m) {                          // template drift — native fallback
      if (window.confirm(textHtml.replace(/<[^>]+>/g, ' '))) cb();
      return;
    }
    $('cart-confirm-title').textContent = title;
    $('cart-confirm-text').innerHTML = textHtml;
    $('cart-confirm-ok').textContent = okLabel;
    confirmAction = cb;
    m.showModal();
  }

  function confirmDeleteUser(id) {
    var u = userById(id);
    var n = st.accounts.filter(function(a) { return a.user_id === id; }).length;
    askConfirm('🗑️ Excluir usuário',
      'Excluir o usuário <b>' + esc(u ? u.name : '—') + '</b>' +
      (n ? ' e suas <b>' + n + ' conta(s)</b> com <b>todas as transações</b>' : '') + '?<br>' +
      '<span class="cart-warn-line">ℹ️ Não há como desfazer.</span>',
      '🗑️ Excluir usuário', function() {
        api('DELETE', '/users/' + id).then(function(res) {
          if (!res.ok) window.alert((res.j && res.j._error) || 'Erro ao excluir.');
          else reload();
        });
      });
  }

  function confirmDeleteAccount(id) {
    var a = stAccount(id);
    var n = a ? (a.tx_count || 0) : 0;
    askConfirm('🗑️ Excluir conta',
      'Excluir a conta <b>' + esc(a ? a.name : '—') + '</b>' +
      (a && a.broker ? ' (' + esc(a.broker) + ')' : '') +
      (n ? ' e suas <b>' + n + ' transação(ões)</b>' : '') + '?<br>' +
      '<span class="cart-warn-line">ℹ️ Não há como desfazer.</span>',
      '🗑️ Excluir conta', function() {
        api('DELETE', '/accounts/' + id).then(function(res) {
          if (!res.ok) window.alert((res.j && res.j._error) || 'Erro ao excluir.');
          else reload();
        });
      });
  }

  function confirmDeleteTx(id) {
    var tx = findTxRow(id);
    askConfirm('🗑️ Excluir transação',
      'Excluir ' + (tx
        ? (tx.type === 'corp'
            ? 'o <b>evento corporativo</b> de <b>' + esc(tx.ticker) + '</b> (' +
              esc(tx.factor_br || '') + ') em ' + esc(tx.date)
            : 'a <b>' + (tx.type === 'buy' ? 'compra' : 'venda') + '</b> de <b>' +
              esc(tx.qty) + ' ' + esc(tx.ticker) + '</b> em ' + esc(tx.date))
        : 'esta transação') +
      '?<br><span class="cart-warn-line">ℹ️ O preço médio e o lucro são recalculados.</span>',
      '🗑️ Excluir transação', function() {
        api('DELETE', '/txs/' + id).then(function(res) {
          if (!res.ok) window.alert((res.j && res.j._error) || 'Erro ao excluir.');
          else {
            // [v1.22] Delete left shorts open? Show the server's warning.
            if (res.j && res.j.warnings && res.j.warnings.length) {
              st.pendingNote = { text: res.j.warnings.join(' '),
                                 until: Date.now() + 15000 };
            }
            // [v1.22.3] ↩️ undo toast.
            showUndoToast(res.j && res.j.undo_label, res.j && res.j.undo_token);
            reload();
            // [v1.22.4] keep an open drawer honest after a delete.
            if (st.drawerTicker) openPositionDetail(st.drawerTicker);
          }
        });
      });
  }

  function toggleWatchAccount(id) {
    var a = stAccount(id);
    if (!a) return;
    api('PUT', '/accounts/' + id, { watch: !a.watch }).then(function() { reload(); });
  }

  // ── 📥 nota import (PDF → preview → commit) [v1.22.2] ──────────────────
  // The dry-run discipline of a money engine: the PDF is parsed on the
  // server into a PREVIEW (nothing written), specs without ticker
  // (modelo B3) get mapped by hand, and only then the commit — one
  // atomic bulk insert with dedup (cnpj + nº nota + pregão) and undo.
  function normSpecKey(market, spec) {
    return (String(market || '').split(' ')[0] + '|' + String(spec || '')).toUpperCase();
  }

  function importMsg(text) {
    $('cart-import-msg').textContent = text || '';
  }

  function openImportModal() {
    if (st.level.kind !== 'account') return;
    st.import = null;
    $('cart-import-file').value = '';
    $('cart-import-preview').innerHTML = '';
    $('cart-import-commit').hidden = true;
    importMsg('');
    $('cart-import-modal').showModal();
  }

  function readImportFile(file) {
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      importMsg('PDF muito grande (limite 5 MB).');
      return;
    }
    var reader = new FileReader();
    reader.onload = function() {
      var b64 = String(reader.result || '').split(',')[1] || '';
      $('cart-import-preview').innerHTML = '<span class="loading">⏳ Lendo a nota…</span>';
      $('cart-import-commit').hidden = true;
      importMsg('');
      api('POST', '/import/nota', { pdf_b64: b64 }).then(function(res) {
        if (!res.ok || !res.j || !res.j.ok) {
          $('cart-import-preview').innerHTML = '';
          importMsg((res.j && res.j._error) || 'Não foi possível ler a nota.');
          return;
        }
        st.import = res.j;
        renderImportPreview();
      }).catch(function(err) {
        importMsg('Erro: ' + err.message);
      });
    };
    reader.readAsDataURL(file);
  }

  function knownTickerList() {
    var seen = {};
    (st.tickers || []).forEach(function(t) { seen[t.ticker] = 1; });
    (st.watchlist || []).forEach(function(w) { seen[w.ticker] = 1; });
    ((st.pos && st.pos.positions) || []).forEach(function(p) { seen[p.ticker] = 1; });
    return Object.keys(seen).sort();
  }

  function renderImportPreview() {
    var p = st.import;
    var box = $('cart-import-preview');
    if (!p) return;
    var acc = stAccount(st.level.id);
    var html = '';

    // header facts — importCell escapes EVERYTHING at the sink (the
    // [v1.28.12] XSS fix: broker/client/conta come from a third-party
    // PDF, so no caller may pass pre-built HTML into the cell value)
    html += '<div class="cart-import-grid">' +
      importCell('Corretora', p.broker + (p.broker_cnpj ? ' · CNPJ ' + p.broker_cnpj : '')) +
      importCell('Nota nº', p.nota + (p.folhas ? ' · folha ' + p.folhas : '')) +
      importCell('Pregão', p.pregao_br) +
      importCell('Cliente', p.client_name + (p.client_cpf ? ' · ' + p.client_cpf : '')) +
      importCell('Conta na corretora', p.account_code || '—') +
      importCell('Destino', '🏦 ' + (acc ? acc.name : '—') +
        ' (usuário ' + ((userById(acc && acc.user_id) || {}).name || '—') + ')') +
      '</div>';

    // dedup — the same nota in two layouts (XP vs modelo B3) is the
    // same import; refuse BEFORE any write.
    if (p.dedup && p.dedup.imported) {
      var ex = p.dedup.existing || {};
      html += '<div class="cart-import-banner is-error">🚫 <b>Esta nota já foi ' +
        'importada</b>' + (ex.imported_at_br ? ' em ' + esc(ex.imported_at_br) : '') +
        (ex.account_name ? ' para a conta ' + esc(ex.account_name) : '') + '. ' +
        'Use ↩️ Desfazer na lista de notas para reimportar.</div>';
    }

    if ((p.warnings || []).length) {
      html += '<div class="cart-import-banner is-warn">⚠️ ' +
        p.warnings.map(esc).join('<br>⚠️ ') + '</div>';
    }

    // ticker mapping (modelo B3 prints no ticker in the spec)
    var nm = p.needs_mapping || {};
    var keys = Object.keys(nm);
    if (keys.length) {
      html += '<div class="cart-import-map"><h4>🔎 Informe o ticker de cada ' +
        'especificação</h4>' +
        '<datalist id="cart-import-datalist">' + knownTickerList().map(function(tk) {
          return '<option value="' + esc(tk) + '"></option>';
        }).join('') + '</datalist>';
      keys.forEach(function(k, i) {
        var s = nm[k];
        html += '<label class="cart-import-maprow">' +
          '<span class="cart-import-mapsec" title="' + esc(s.market + ' — ' + s.spec) + '">' +
          esc(s.spec) + ' <em>(' + esc(s.market.toLowerCase()) + ')</em></span>' +
          '<input type="text" class="cart-import-mapinput" data-map="' + esc(k) +
          '" list="cart-import-datalist" maxlength="8" placeholder="' +
          esc(s.suggest || 'TICKER') + '" value="' + esc(s.suggest || '') +
          '" style="text-transform: uppercase;" autocomplete="off">' +
          '</label>';
      });
      html += '</div>';
    }

    // options
    var hasFrac = (p.trades || []).some(function(t) { return t.fractional && t.ticker; });
    html += '<div class="cart-import-opts">' +
      '<label class="cart-check"><input type="checkbox" id="cart-import-merge"' +
      (hasFrac ? ' checked' : ' disabled') + '> Unificar fracionário com o lote ' +
      'padrão (KLBN4F → KLBN4 — mesmo papel, PM único)</label>' +
      '<span class="cart-muted">' + (p.pages || '?') + ' página(s) · extração ' +
      esc(p.engine || '?') + '</span></div>';

    // trades table
    html += '<div class="cart-table-wrap"><table class="val-table cart-table">' +
      '<thead><tr><th>Mercado</th><th>Especificação</th><th>Ticker</th>' +
      '<th>C/V</th><th class="th-num">Qtd</th><th class="th-num">Preço</th>' +
      '<th class="th-num">Valor</th><th class="th-num">Taxas</th></tr></thead><tbody id="cart-import-rows">';
    html += importRowsHtml(p, {});
    html += '</tbody></table></div>';
    html += '<p class="cart-note-line">💰 Taxas da nota (R$ ' +
      esc(String(p.fees_total).replace('.', ',')) + ') rateadas pelo valor de cada ' +
      'negócio — a soma fecha exata no centavo.' +
      (p.irrf ? ' IRRF retido: R$ ' + esc(String(p.irrf).replace('.', ',')) +
        ' (não entra nas taxas — compensável no IR anual).' : '') +
      (p.unsupported_count ? ' ⛔ ' + esc(String(p.unsupported_count)) +
        ' negócio(s) em mercado não suportado ficam de fora.' : '') + '</p>';

    box.innerHTML = html;

    // live mapping → table ticker cells + spec auto-copy between markets
    box.querySelectorAll('[data-map]').forEach(function(inp) {
      inp.addEventListener('input', function() {
        var k = inp.getAttribute('data-map');
        var v = (inp.value || '').trim().toUpperCase();
        // same spec in another market → copy (VISTA + FRACIONARIO of the
        // same paper are two keys, one ticker)
        var spec = k.split('|').slice(1).join('|');
        box.querySelectorAll('[data-map]').forEach(function(other) {
          var ok2 = other.getAttribute('data-map');
          if (other !== inp && ok2.split('|').slice(1).join('|') === spec && !other.value) {
            other.value = v;
          }
        });
        refreshImportRows();
      });
    });
    var merge = $('cart-import-merge');
    if (merge) merge.addEventListener('change', refreshImportRows);

    var dup = p.dedup && p.dedup.imported;
    var btn = $('cart-import-commit');
    btn.hidden = !!dup;
    btn.textContent = '✅ Importar ' + (p.trades || []).length + ' negócio(s)';
  }

  function importCell(label, valueText) {
    // [v1.28.12] THE SINK ESCAPES EVERYTHING — the label AND the value.
    // The value fields come from a third-party PDF parsed server-side
    // (broker name, client name, account code); one pre-esc call site
    // used to leave the raw string in the HTML (the proven injection:
    // importCell('Cliente', p.client_name + …) rendered <script> raw).
    // Rule: callers pass PLAIN text — this is the one esc() that counts.
    return '<div class="cart-import-cell"><span>' + esc(label) + '</span>' +
      '<b>' + esc(valueText == null || valueText === '' ? '—' : valueText) + '</b></div>';
  }

  function importMapping() {
    var map = {};
    document.querySelectorAll('#cart-import-preview [data-map]').forEach(function(inp) {
      map[inp.getAttribute('data-map')] = (inp.value || '').trim().toUpperCase();
    });
    return map;
  }

  function importRowsHtml(p, map) {
    var merge = !!($('cart-import-merge') && $('cart-import-merge').checked);
    return (p.trades || []).map(function(t) {
      var tk = t.ticker;
      if (!tk) tk = map[normSpecKey(t.market, t.spec)] || '';
      if (tk && merge && t.ticker_base && t.ticker !== t.ticker_base) tk = t.ticker_base;
      var ok = /^[A-Z][A-Z0-9]{3,5}\d{1,2}[A-Z]?$/.test(tk);
      return '<tr' + (tk && !ok ? ' class="is-map-bad"' : '') + '>' +
        '<td>' + esc(t.market === 'FRACIONARIO' ? 'Fracionário' : 'À vista') + '</td>' +
        '<td class="cart-name" title="' + esc(t.spec) + '">' + esc(t.spec) + '</td>' +
        '<td class="cart-tk">' + (ok ? esc(tk)
          : (tk ? '<span class="val-neg">' + esc(tk) + '</span>'
                : '<span class="muted">⚠️ mapear</span>')) + '</td>' +
        '<td><span class="cart-type ' + (t.side === 'buy' ? 'is-buy' : 'is-sell') + '">' +
          (t.side === 'buy' ? '✅ C' : '❌ V') + '</span>' + (t.day ? ' ' +
          flagHtml('⏱️', 'Negócio marcado como day trade na nota') : '') + '</td>' +
        '<td class="val-val">' + esc(String(t.qty).replace('.', ',')) + '</td>' +
        '<td class="val-val">' + valNumHtml(moneyStr(t.price)) + '</td>' +
        '<td class="val-val">' + valNumHtml(moneyStr(t.value)) + '</td>' +
        '<td class="val-val">' + valNumHtml(moneyStr(t.fees)) + '</td>' +
        '</tr>';
    }).join('');
  }

  function refreshImportRows() {
    var rows = $('cart-import-rows');
    if (rows && st.import) {
      rows.innerHTML = importRowsHtml(st.import, importMapping());
    }
  }

  function commitImport() {
    var p = st.import;
    if (!p) return;
    var map = importMapping();
    var merge = !!($('cart-import-merge') && $('cart-import-merge').checked);
    var trades = (p.trades || []).map(function(t) {
      var tk = t.ticker;
      if (!tk) tk = map[normSpecKey(t.market, t.spec)] || '';
      if (tk && merge && t.ticker_base && t.ticker !== t.ticker_base) tk = t.ticker_base;
      return { ticker: tk, type: t.side, quantity: t.qty,
               price: t.price, fees: t.fees, date: p.pregao };
    });
    var missing = trades.some(function(t) { return !t.ticker; });
    if (missing) {
      importMsg('Informe o ticker de todas as especificações antes de importar.');
      return;
    }
    var btn = $('cart-import-commit');
    btn.disabled = true;
    btn.textContent = '⏳ Importando…';
    api('POST', '/import/commit', {
      account_id: st.level.id,
      broker: p.broker_short || p.broker, broker_cnpj: p.broker_cnpj,
      nota: p.nota, pregao: p.pregao, client_name: p.client_name,
      fees_total: p.fees_total, irrf: p.irrf, trades: trades,
    }).then(function(res) {
      btn.disabled = false;
      btn.textContent = '✅ Importar';
      if (!res.ok) {
        var j = res.j || {};
        if (j.errors && j.errors.trades) {
          var first = Object.keys(j.errors.trades)[0];
          var fe = j.errors.trades[first];
          var fld = Object.keys(fe)[0];
          importMsg('Negócio ' + (Number(first) + 1) + ': ' + fe[fld]);
        } else {
          importMsg(j._error || 'Erro ao importar.');
        }
        return;
      }
      $('cart-import-modal').close();
      st.pendingNote = {
        text: 'Nota ' + p.nota + ' importada: ' + res.j.created +
              ' negócio(s) em ' + (stAccount(st.level.id) || {}).name + '.',
        until: Date.now() + 15000,
      };
      reload();
    }).catch(function(err) {
      btn.disabled = false;
      btn.textContent = '✅ Importar';
      importMsg('Erro: ' + err.message);
    });
  }

  // ── [v2.0.11 fix 1] 📊 planilha import (CSV/XLSX) — the nota's twin ──
  // The user's ask: "make a button to import from those cvs or xlsx like
  // the exemples i uploaded" (Ticket, Data Compra, Quantidade, Valor
  // Compra) BESIDES the nota PDF. Same two-step contract: the preview is
  // a pure parse (no write); the commit sends only the OK rows back, the
  // server re-validates + writes atomically + registers the import (one
  // ↩️ Desfazer removes it all; the same file is refused a second time).
  function sheetMsg(text, isError) {
    // the same .cart-modal-msg importMsg uses (danger-red by design).
    var el = $('cart-sheet-msg');
    if (!el) return;
    el.textContent = text || '';
  }

  function openSheetModal() {
    st.sheet = null;
    $('cart-sheet-file').value = '';
    $('cart-sheet-preview').innerHTML = '';
    $('cart-sheet-commit').hidden = true;
    sheetMsg('');
    // the account select — grouped by user (the tx modal's own twin);
    // inside an account it preselects itself.
    var groups = {};
    (st.accounts || []).forEach(function(a) {
      var g = a.user_name || a.user_id;
      (groups[g] = groups[g] || []).push(a);
    });
    var html = '';
    Object.keys(groups).forEach(function(g) {
      html += '<optgroup label="' + esc(g) + '">';
      groups[g].forEach(function(a) {
        html += '<option value="' + esc(a.id) + '">' +
          esc(a.name + (a.broker ? ' · ' + a.broker : '')) + '</option>';
      });
      html += '</optgroup>';
    });
    var sel = $('cart-sheet-account');
    if (!st.accounts.length || !html) {
      sel.innerHTML = '<option value="">— crie uma conta primeiro —</option>';
    } else {
      sel.innerHTML = html;
      if (st.level.kind === 'account') sel.value = st.level.id;
    }
    $('cart-sheet-modal').showModal();
  }

  function readSheetFile(file) {
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      sheetMsg('Arquivo muito grande (limite 5 MB).', true);
      return;
    }
    var reader = new FileReader();
    reader.onload = function() {
      var b64 = String(reader.result || '').split(',')[1] || '';
      $('cart-sheet-preview').innerHTML =
        '<span class="loading">⏳ Lendo a planilha…</span>';
      $('cart-sheet-commit').hidden = true;
      sheetMsg('');
      api('POST', '/import/spreadsheet',
          { file_b64: b64, filename: file.name })
        .then(function(res) {
          if (!res.ok || !res.j || !res.j.ok) {
            $('cart-sheet-preview').innerHTML = '';
            sheetMsg((res.j && res.j._error) ||
                     'Não foi possível ler a planilha.', true);
            return;
          }
          st.sheet = res.j;
          renderSheetPreview();
        })
        .catch(function(err) {
          sheetMsg('Erro: ' + err.message, true);
        });
    };
    reader.readAsDataURL(file);
  }

  function renderSheetPreview() {
    var p = st.sheet;
    var box = $('cart-sheet-preview');
    if (!p || !box) return;
    var s = p.summary || {};
    var accSel = $('cart-sheet-account');
    var acc = stAccount(accSel.value);
    var user = userById(acc && acc.user_id) || {};
    var html = '<div class="cart-import-grid">' +
      importCell('Arquivo', s.file) +
      importCell('Linhas', s.n_rows) +
      importCell('Válidas', s.n_ok) +
      importCell('Com erro', s.n_error) +
      importCell('Tickers', (s.tickers || []).join(', ')) +
      importCell('Período', (s.date_min_br || '—') + ' → ' +
        (s.date_max_br || '—')) +
      // [v2.0.14] deepseek 11 — the summary's Total INCLUDES the fees
      // while the row Totals don't (qty × price): the label says it,
      // and the Taxas cell carries the difference.
      importCell('Total (com taxas)', s.total_br) +
      importCell('Taxas', s.fees_br || 'R$ 0,00') +
      importCell('Destino', acc ? '🏦 ' + acc.name +
        ' (usuário ' + (user.name || '—') + ')' : '—') +
      '</div>';
    if (s.n_error) {
      // [v2.0.13] the banner points at the FIRST error's line (mistral
      // D-S3's fix-and-resend loop: a 5.000-row preview scrolls the
      // first error out of view — the line number is the pointer).
      var firstErr = ((p.errors || [])[0] || {}).line;
      html += '<div class="cart-import-banner is-warn">⚠️ ' +
        s.n_error + ' linha(s) com erro ficam DE FORA da importação ' +
        (firstErr ? '(primeira na linha ' + firstErr + ') ' : '') +
        '(corrija a planilha e reenvie para importá-las).</div>';
    }
    html += '<div class="cart-table-wrap"><table class="val-table cart-table">' +
      '<thead><tr><th>Linha</th><th>Ticker</th><th>Data</th><th>Tipo</th>' +
      '<th class="th-num">Qtd</th><th class="th-num">Valor</th>' +
      // [v2.0.14] deepseek 11 — the Taxas column explains the row Total
      // (qty × price, SEM taxas) vs the summary's Total (com taxas).
      '<th class="th-num">Taxas</th>' +
      '<th class="th-num">Total</th><th>Observação</th></tr></thead><tbody>' +
      (p.rows || []).map(function(r) {
        return '<tr>' +
          '<td class="val-val">' + esc(String(r.line)) + '</td>' +
          '<td class="cart-tk">' + esc(r.ticker || '—') + '</td>' +
          '<td>' + esc(r.date_br) + '</td>' +
          '<td><span class="cart-type ' +
            (r.type === 'buy' ? 'is-buy' : 'is-sell') + '">' +
            (r.type === 'buy' ? '✅ Compra' : '❌ Venda') + '</span></td>' +
          '<td class="val-val">' + esc(r.qty_br) + '</td>' +
          // [v2.0.14] deepseek 4 — a DERIVED price (Valor Total ÷ Qtd)
          // carries its own tooltip so the 4-decimal read explains itself.
          '<td class="val-val"' + (r.derived_price ?
            ' title="Preço derivado: Valor Total ÷ Quantidade"' : '') + '>' +
            valNumHtml(r.price_br) + '</td>' +
          '<td class="val-val">' + (r.fees_br && r.fees_br !== '—' ?
            esc(r.fees_br) : '<span class="muted">—</span>') + '</td>' +
          '<td class="val-val">' + valNumHtml(r.total_br) + '</td>' +
          '<td>' + (r.error ? '<span class="val-neg">' + esc(r.error) +
            '</span>' : '<span class="muted">—</span>') + '</td>' +
          '</tr>';
      }).join('') + '</tbody></table></div>';
    box.innerHTML = html;
    var btn = $('cart-sheet-commit');
    btn.hidden = !s.n_ok;
    btn.textContent = '✅ Importar ' + s.n_ok + ' transação(ões)';
  }

  function commitSheet() {
    var p = st.sheet;
    if (!p) return;
    var accSel = $('cart-sheet-account');
    var accId = accSel.value;
    var acc = stAccount(accId);
    if (!accId || !acc) {
      sheetMsg('Selecione a conta de destino.', true);
      return;
    }
    var rows = (p.rows || []).filter(function(r) { return !r.error; })
      .map(function(r) {
        // [v2.0.15] `line` rides the payload too (the commit error's
        // sheet line): the server echoes it back as _sheet_line on the
        // offending row's error so the banner points at the REAL line
        // even after the per-row dedup removed earlier rows from the
        // commit's index space.
        return { ticker: r.ticker, type: r.type, quantity: r.quantity,
                price: r.price, fees: r.fees || 0, date: r.date,
                line: r.line };
      });
    if (!rows.length) {
      sheetMsg('Nenhuma linha válida para importar.', true);
      return;
    }
    var btn = $('cart-sheet-commit');
    btn.disabled = true;
    btn.textContent = '⏳ Importando…';
    api('POST', '/import/spreadsheet/commit', {
      account_id: accId, file_name: (p.summary || {}).file || 'planilha',
      rows: rows,
    }).then(function(res) {
      btn.disabled = false;
      btn.textContent = '✅ Importar';
      var j = res.j || {};
      if (!res.ok) {
        if (j.errors && j.errors.rows) {
          var first = Object.keys(j.errors.rows)[0];
          var fe = j.errors.rows[first];
          // [v2.0.15] The field error key skips the "_"-prefixed
          // metadata keys (_sheet_line).
          var fld = Object.keys(fe).filter(function(k) {
            return k.charAt(0) !== '_';
          })[0];
          // [v2.0.13] the error names the SHEET line (mistral D-B2): the
          // server keys commit errors by the index within the OK-rows
          // payload — the old "index + 1" pointed at a row of the
          // ORIGINAL file that might not even be the offending one
          // (the preview's Linha column counts header + error rows).
          // The preview rows carry their own sheet line — map the index
          // back to the preview row and say what the preview says.
          // [v2.0.15] _sheet_line WINS when present (the openai
          // review's P2): the commit's index space is the FILTERED
          // payload (post-dedup), so index math alone points at the
          // wrong preview row whenever earlier rows were skipped as
          // already booked — the server now echoes the offending row's
          // own sheet line.
          var okRows = (p.rows || []).filter(function(r) { return !r.error; });
          var sentRow = rows[Number(first)];
          var lineNo = (typeof fe._sheet_line === 'number')
            ? fe._sheet_line
            : (sentRow && sentRow.line)
              ? sentRow.line
              : (okRows[Number(first)] || {}).line
                ? okRows[Number(first)].line
                : (Number(first) + 1);
          sheetMsg('Linha ' + lineNo + ': ' + fe[fld], true);
        } else {
          sheetMsg(j._error || 'Erro ao importar.', true);
        }
        return;
      }
      $('cart-sheet-modal').close();
      // [v2.0.14] The per-row dedup's own line (claude 1 + openai 1's
      // rework): a corrected/growing re-send imports only the NEW rows —
      // the banner says how many were already in the book so the
      // "3 imported" on a 4-row file doesn't read as a miss.
      st.pendingNote = {
        text: 'Planilha importada: ' + j.created +
              ' transação(ões) em ' + acc.name + '.' +
              (j.skipped_already
                 ? ' (' + j.skipped_already + ' já estavam no livro — ' +
                   'linhas repetidas ficaram de fora.)'
                 : ''),
        until: Date.now() + 15000,
      };
      reload();
    }).catch(function(err) {
      btn.disabled = false;
      btn.textContent = '✅ Importar';
      sheetMsg('Erro: ' + err.message, true);
    });
  }

  // ── imported-notas registry (per account) ───────────────────────────────
  function loadNotas() {
    var box = $('cart-notas');
    if (!box || st.level.kind !== 'account') return;
    // [v2.0.11] same flight token (openai 1.7): a slow account-A
    // response can no longer render account B's notas.
    var gen = (st.notasGen = (st.notasGen || 0) + 1);
    var wantAcc = st.level.id;
    api('GET', '/import/notas?account_id=' + encodeURIComponent(wantAcc))
      .then(function(res) {
        if (gen !== st.notasGen || st.level.id !== wantAcc) return;
        if (!res.ok || !res.j || !res.j.ok) return;
        renderNotas(res.j.notas || []);
      });
  }

  function renderNotas(notas) {
    var box = $('cart-notas');
    if (!box) return;
    if (!notas.length) {
      box.innerHTML = '';
      return;
    }
    var rows = notas.map(function(n) {
      return '<tr>' +
        '<td class="cart-tk" title="CNPJ ' + esc(n.broker_cnpj) + '">' + esc(n.nota) + '</td>' +
        '<td>' + esc(n.broker || '—') + '</td>' +
        '<td>' + esc(fmtDate(n.pregao)) + '</td>' +
        '<td class="val-val">' + esc(String(n.alive)) + (n.alive !== n.trade_count
            ? ' <span class="muted" title="Negócios da nota que ainda existem (algum foi editado/excluído)">' +
              'de ' + esc(String(n.trade_count)) + '</span>' : '') + '</td>' +
        '<td class="val-val">' + valNumHtml(moneyStr(n.fees_total || 0)) + '</td>' +
        '<td class="val-val">' + (n.irrf ? valNumHtml(moneyStr(n.irrf)) : '<span class="muted">—</span>') + '</td>' +
        '<td class="cart-actions">' +
          '<button class="cart-icon-btn" data-un="' + esc(n.id) +
            '" title="↩️ Desfazer importação (remove os negócios da nota)">↩️</button>' +
        '</td></tr>';
    }).join('');
    box.innerHTML = '<div class="cart-sec-head"><h3>📥 Notas importadas nesta conta</h3></div>' +
      '<div class="cart-table-wrap"><table class="val-table cart-table">' +
      '<thead><tr><th>Nota</th><th>Corretora</th><th>Pregão</th>' +
      '<th class="th-num">Negócios</th><th class="th-num">Taxas</th>' +
      '<th class="th-num">IRRF</th><th></th></tr></thead><tbody>' + rows +
      '</tbody></table></div>' +
      '<p class="cart-note-line">ℹ️ Cada transação importada carrega a etiqueta ' +
      '📝 “NC &lt;nº&gt; · corretora · data”. ↩️ remove TODOS os negócios da nota ' +
      '(transações editadas mantêm as alterações fora da nota… confira o contador).</p>';
  }

  function confirmUndoNota(id) {
    askConfirm('↩️ Desfazer importação',
      'Remover <b>todos os negócios importados</b> desta nota?<br>' +
      '<span class="cart-warn-line">ℹ️ O preço médio e o lucro são recalculados.</span>',
      '↩️ Desfazer', function() {
        api('DELETE', '/import/nota/' + encodeURIComponent(id)).then(function(res) {
          if (!res.ok) window.alert((res.j && res.j._error) || 'Erro ao desfazer.');
          else {
            if (res.j && res.j.warnings && res.j.warnings.length) {
              st.pendingNote = { text: res.j.warnings.join(' '),
                                 until: Date.now() + 15000 };
            }
            reload();
          }
        });
      });
  }

  // ── manage modal (⭐ observados + 📇 cadastro) ──────────────────────────
  function renderManage() {
    var box = $('cart-manage-body');
    var html = '';

    // ⭐ Tickers observados
    html += '<section class="cart-manage-sec"><h4>⭐ Tickers observados no Painel</h4>' +
      '<div class="cart-watch-add">' +
      '<input type="text" id="cart-watch-input" maxlength="8" placeholder="PETR4" ' +
      'style="text-transform: uppercase;" aria-label="Ticker">' +
      '<button class="cart-btn" id="cart-watch-add">➕ Adicionar</button></div>';
    html += st.watchlist.length ? '<ul class="cart-manage-list">' +
      st.watchlist.map(function(w) {
        return '<li><span class="cart-mname">' + esc(w.ticker) + '</span>' +
          '<span class="cart-actions">' +
          '<button class="cart-icon-btn" data-dw="' + esc(w.ticker) +
          '" title="🗑️ Remover dos observados">🗑️</button>' +
          '</span></li>';
      }).join('') + '</ul>'
      : '<p class="cart-muted">💡 Nenhum ticker observado — adicione pelo campo ' +
        'acima ou pela ⭐ na página da empresa.</p>';
    html += '</section>';

    // 📇 Cadastro (ticker metadata)
    html += '<section class="cart-manage-sec"><h4>📇 Cadastro de tickers</h4>' +
      '<p class="cart-muted">💡 Nome e setor vêm do CVM (FCA/CAD) na primeira ' +
      'transação; use 🔄 para buscar de novo.</p>';
    html += st.tickers.length ? '<div class="cart-table-wrap"><table class="val-table">' +
      '<thead><tr><th>Ticker</th><th>Nome</th><th>Setor</th><th></th></tr></thead><tbody>' +
      st.tickers.map(function(t) {
        return '<tr><td class="cart-tk">' + esc(t.ticker) + '</td>' +
          '<td class="cart-name" title="' + esc(t.name) + '">' + esc(t.name || '—') + '</td>' +
          '<td class="cart-sector" title="' + esc(t.sector) + '">' + esc(t.sector || '—') + '</td>' +
          '<td class="cart-actions"><button class="cart-icon-btn" data-rt="' + esc(t.ticker) +
          '" title="🔄 Buscar nome/setor no CVM">🔄</button></td></tr>';
      }).join('') + '</tbody></table></div>'
      : '<p class="cart-muted">Os tickers aparecem aqui após a primeira transação.</p>';
    html += '</section>';

    // [v1.22.3] 🔔 Alertas de preço (roadmap 6) — the form + the live
    // list (fetched async into the placeholder div below).
    html += '<section class="cart-manage-sec"><h4>🔔 Alertas de preço</h4>' +
      '<p class="cart-muted">💡 Aviso quando a cotação cruza o limite — ' +
      'aparece no topo da página da conta (e aqui, com a cotação atual).</p>' +
      '<div class="cart-watch-add">' +
      '<input type="text" id="cart-alert-ticker" maxlength="8" placeholder="PETR4" ' +
      'style="text-transform: uppercase;" aria-label="Ticker do alerta">' +
      '<select id="cart-alert-op" class="cart-select" aria-label="Condição">' +
        '<option value="above">acima de</option>' +
        '<option value="below">abaixo de</option></select>' +
      '<input type="text" id="cart-alert-price" inputmode="decimal" placeholder="0,00" ' +
        'aria-label="Preço" style="max-width: 110px;">' +
      '<button class="cart-btn" id="cart-alert-add">➕ Criar</button></div>' +
      '<div id="cart-alert-list"></div></section>';

    // [v1.22.3] 💾 Backup — export the store JSON / restore from a file
    // (validate-then-swap on the server; the .bak of the current file
    // is automatic).
    html += '<section class="cart-manage-sec"><h4>💾 Backup da carteira</h4>' +
      '<p class="cart-muted">💡 O arquivo é o webui_portfolio.json completo — ' +
      'usuários, contas, transações, alertas e notas importadas.</p>' +
      '<div class="cart-backup-row">' +
      '<button class="cart-btn" id="cart-export-btn">⬇️ Exportar (JSON)</button>' +
      '<button class="cart-btn" id="cart-restore-btn">⬆️ Restaurar arquivo…</button>' +
      '<input type="file" id="cart-restore-file" accept="application/json,.json" hidden>' +
      '</div></section>';

    box.innerHTML = html;

    loadAlertsManage();

    box.querySelectorAll('[data-dw]').forEach(function(b) {
      b.addEventListener('click', function() {
        var tk = b.getAttribute('data-dw');
        // [fix 2] confirmation for the watchlist removal too (it was a
        // one-click silent delete before).
        askConfirm('🗑️ Remover dos observados',
          'Remover <b>' + esc(tk) + '</b> dos Tickers Observados no Painel?',
          '🗑️ Remover', function() {
            api('DELETE', '/watchlist/' + encodeURIComponent(tk))
              .then(function(res) {
                if (!res.ok) $('cart-manage-msg').textContent = (res.j && res.j._error) || 'Erro.';
                else { $('cart-manage-msg').textContent = ''; reload(); }
              });
          });
      });
    });
    box.querySelectorAll('[data-rt]').forEach(function(b) {
      b.addEventListener('click', function() {
        var tk = b.getAttribute('data-rt');
        b.disabled = true; b.textContent = '⏳';
        api('POST', '/tickers/' + encodeURIComponent(tk) + '/refresh', {})
          .then(function() { setTimeout(loadState, 1200); });
      });
    });
    var addBtn = box.querySelector('#cart-watch-add');
    var addInput = box.querySelector('#cart-watch-input');
    function doAddWatch() {
      var v = (addInput.value || '').trim().toUpperCase();
      if (!v) return;
      api('POST', '/watchlist', { ticker: v }).then(function(res) {
        if (!res.ok) {
          $('cart-manage-msg').textContent =
            (res.j && res.j.errors && res.j.errors.ticker) || 'Ticker inválido.';
          return;
        }
        $('cart-manage-msg').textContent = '';
        reload();
      });
    }
    if (addBtn) addBtn.addEventListener('click', doAddWatch);
    if (addInput) addInput.addEventListener('keydown', function(e) {
      if (e.key === 'Enter') { e.preventDefault(); doAddWatch(); }
    });

    // [v1.22.3] Alertas + backup wiring (the sections above).
    wireAlertsManage();
    wireBackupManage();
  }

  // ── [v1.22.3] Gerenciar: the alerts section ────────────────────────────
  function loadAlertsManage() {
    var box = $('cart-alert-list');
    if (!box) return;
    api('GET', '/alerts').then(function(res) {
      if (!res.ok || !res.j || !res.j.ok) {
        box.innerHTML = '<p class="cart-muted">' +
          esc((res.j && (res.j._error || res.j.quotes_note)) || 'Erro') + '</p>';
        return;
      }
      var alerts = res.j.alerts || [];
      if (!alerts.length) {
        box.innerHTML = '<p class="cart-muted">Nenhum alerta — crie o primeiro ' +
          'acima (ex: PETR4 acima de 40).</p>';
        return;
      }
      box.innerHTML = '<div class="cart-table-wrap"><table class="val-table">' +
        '<thead><tr><th>Ticker</th><th>Condição</th><th class="th-num">Limite</th>' +
        '<th class="th-num">Cotação</th><th>Estado</th><th></th></tr></thead><tbody>' +
        alerts.map(function(a) {
          var state = a.triggered === true
            ? '<span class="val-pos">🔔 disparado</span>'
            : (a.triggered === false
                ? '<span class="val-zero">aguardando</span>'
                : '<span class="muted">sem cotação</span>');
          return '<tr><td class="cart-tk">' + esc(a.ticker) + '</td>' +
            '<td>' + (a.op === 'above' ? 'acima de' : 'abaixo de') + '</td>' +
            '<td class="val-val">' + esc(a.price_br || '—') + '</td>' +
            '<td class="val-val">' + esc(a.current || '—') +
              (a.quote_date ? ' <span class="muted">(' + esc(fmtDate(a.quote_date)) + ')</span>' : '') + '</td>' +
            '<td>' + state + '</td>' +
            '<td class="cart-actions"><button class="cart-icon-btn" data-dal="' + esc(a.id) +
              '" title="🗑️ Remover alerta">🗑️</button></td></tr>';
        }).join('') + '</tbody></table></div>';
      box.querySelectorAll('[data-dal]').forEach(function(b) {
        b.addEventListener('click', function() {
          api('DELETE', '/alerts/' + b.getAttribute('data-dal'))
            .then(function() { loadState(); loadAlertsManage(); });
        });
      });
    });
  }

  function wireAlertsManage() {
    var addBtn = $('cart-alert-add');
    if (!addBtn) return;
    var priceEl = $('cart-alert-price');
    brCents(priceEl);
    function doAddAlert() {
      var tk = ($('cart-alert-ticker').value || '').trim().toUpperCase();
      var price = parseBr(priceEl.value);
      api('POST', '/alerts', {
        ticker: tk, op: $('cart-alert-op').value, price: price,
      }).then(function(res) {
        if (!res.ok) {
          $('cart-manage-msg').textContent =
            (res.j && res.j.errors && (res.j.errors.ticker ||
                                       res.j.errors.price)) || 'Alerta inválido.';
          return;
        }
        $('cart-manage-msg').textContent = '';
        $('cart-alert-ticker').value = '';
        priceEl.value = '';
        loadState();
        loadAlertsManage();
      });
    }
    addBtn.addEventListener('click', doAddAlert);
    $('cart-alert-ticker').addEventListener('keydown', function(e) {
      if (e.key === 'Enter') { e.preventDefault(); doAddAlert(); }
    });
  }

  // ── [v1.22.3] Gerenciar: export / restore the store ───────────────────
  function wireBackupManage() {
    var exp = $('cart-export-btn');
    if (!exp) return;
    exp.addEventListener('click', function() {
      fetch('/api/webui/portfolio/export')
        .then(function(r) { return r.json(); })
        .then(function(data) {
          var blob = new Blob(
            [JSON.stringify(data, null, 2)],
            { type: 'application/json' });
          var a = document.createElement('a');
          a.href = URL.createObjectURL(blob);
          a.download = 'webui_portfolio_' + new Date().toISOString().slice(0, 10) +
                       '.json';
          document.body.appendChild(a);
          a.click();
          a.remove();
          setTimeout(function() { URL.revokeObjectURL(a.href); }, 5000);
        });
    });
    var fileBtn = $('cart-restore-btn');
    var fileEl = $('cart-restore-file');
    if (!fileBtn || !fileEl) return;
    fileBtn.addEventListener('click', function() { fileEl.click(); });
    fileEl.addEventListener('change', function() {
      var f = this.files && this.files[0];
      this.value = '';
      if (!f) return;
      if (f.size > 20 * 1024 * 1024) {
        $('cart-manage-msg').textContent = 'Arquivo muito grande (limite 20 MB).';
        return;
      }
      var reader = new FileReader();
      reader.onload = function() {
        var payload;
        try { payload = JSON.parse(String(reader.result)); }
        catch (err) {
          $('cart-manage-msg').textContent = 'JSON ilegível: ' + err.message;
          return;
        }
        askConfirm('⬆️ Restaurar carteira',
          'Substituir <b>TODA a carteira atual</b> pelo conteúdo de <b>' +
          esc(f.name) + '</b>?<br>' +
          '<span class="cart-warn-line">⚠️ Usuários, contas, transações, alertas ' +
          'e notas importadas serão trocados pelos do arquivo (o servidor ' +
          'guarda um .bak do atual).</span>',
          '⬆️ Restaurar', function() {
            api('POST', '/restore', payload).then(function(res) {
              if (!res.ok) {
                $('cart-manage-msg').textContent =
                  (res.j && res.j._error) || 'Erro ao restaurar.';
                return;
              }
              $('cart-manage-msg').textContent = '';
              $('cart-manage-modal').close();
              st.level = { kind: 'users' };
              reload();
            });
          });
      };
      reader.readAsText(f);
    });
  }

  // ── ONE delegated click handler for the whole page ─────────────────────
  root.addEventListener('click', function(e) {
    var el = e.target && e.target.closest ? e.target.closest(
      '[data-act],[data-nav],[data-view],[data-eu],[data-du],[data-aw],' +
      '[data-ea],[data-da],[data-qb],[data-qs],[data-et],[data-dt],[data-un],' +
      '[data-ef],[data-df],[data-pd],[data-usertab],[data-sust-refresh],[data-dclose],[data-rt],[data-rd],[data-re],[data-rp],' +
      '.cart-ucard') : null;
    if (!el) return;

    // [v2.1.7] the 🔄 Atualizar button on the 🌱 Sustentabilidade pane —
    // a forced refetch that bypasses (and replaces) the tab memo.
    if (el.hasAttribute('data-sust-refresh')) {
      st.sustMemo = null;
      loadProvSust(true);
      return;
    }

    // [v2.1.7] the 👤 user level's SUBTAB bar (🏦 Contas ↔ 🧾 IR): the
    // choice rides st.userTab and re-renders the level from the warm
    // directory data — no refetch, no level change.
    if (el.hasAttribute('data-usertab')) {
      var utab = el.getAttribute('data-usertab');
      if (utab !== (st.userTab || 'accounts')) {
        st.userTab = utab;
        renderUserPage();
      }
      return;
    }

    if (el.hasAttribute('data-act')) {
      var act = el.getAttribute('data-act');
      if (act === 'user') openUserModal();
      else if (act === 'account') openAccountModal();
      else if (act === 'tx') openTxModal();
      else if (act === 'fund') openFundModal();   // [v2.0.9] aporte/retirada
      else if (act === 'import') openImportModal();
      else if (act === 'import-sheet') openSheetModal();  // [v2.0.11 fix 1]
      else if (act === 'sim') openSimModal();   // [v1.22.3] what-if
      else if (act === 'manage') {
        $('cart-manage-msg').textContent = '';
        renderManage();
        $('cart-manage-modal').showModal();
      } else if (act === 'reload') reload();
      return;
    }
    if (el.hasAttribute('data-nav')) {
      goto(el.getAttribute('data-nav'), el.getAttribute('data-id'));
      return;
    }
    if (el.hasAttribute('data-view')) {
      // [v2.1.13] switchView() runs the pane/lazy-loader logic (the same
      // extraction carteiraPop uses) + the view URL follows (a history
      // entry per subtab — reload lands on the right tab, the user's ask).
      switchView(el.getAttribute('data-view'));
      if (!_carteiraSilent && st.level.kind === 'account' &&
          location.pathname !== viewUrl(st.view)) {
        try { history.pushState({ webuiNav: 'self' }, '',
                                viewUrl(st.view) + location.search); }
        catch (err) { /* noop */ }
      }
      return;
    }
    if (el.hasAttribute('data-pd')) { openPositionDetail(el.getAttribute('data-pd')); return; }
    if (el.hasAttribute('data-dclose')) { closeDrawer(); return; }
    if (el.hasAttribute('data-eu')) { openUserModal(el.getAttribute('data-eu')); return; }
    if (el.hasAttribute('data-du')) { confirmDeleteUser(el.getAttribute('data-du')); return; }
    if (el.hasAttribute('data-aw')) { toggleWatchAccount(el.getAttribute('data-aw')); return; }
    if (el.hasAttribute('data-ea')) { openAccountModal(el.getAttribute('data-ea')); return; }
    if (el.hasAttribute('data-da')) { confirmDeleteAccount(el.getAttribute('data-da')); return; }
    if (el.hasAttribute('data-et')) { openTxModal(el.getAttribute('data-et')); return; }
    if (el.hasAttribute('data-dt')) { confirmDeleteTx(el.getAttribute('data-dt')); return; }
    if (el.hasAttribute('data-ef')) { openFundModal(el.getAttribute('data-ef')); return; }
    if (el.hasAttribute('data-df')) { confirmDeleteFund(el.getAttribute('data-df')); return; }
    if (el.hasAttribute('data-rt')) { toggleRecurrence(el.getAttribute('data-rt')); return; }
    // [v2.0.18] the 🔁 dry-run preview (the modal fetches read-only)
    if (el.hasAttribute('data-rp')) { openRecPreview(); return; }
    if (el.hasAttribute('data-rd')) { confirmDeleteRecurrence(el.getAttribute('data-rd')); return; }
    // [v2.0.11] ✏️ edit a 🔁 agendamento — the same modal, pre-filled
    // with the RULE (start date, day, price mode, end, note), saving via
    // PUT /recurrences/{id} (mistral O2's feature fix — the hint's
    // "edite na aba 📅 Agenda" is finally true).
    if (el.hasAttribute('data-re')) { editRecurrence(el.getAttribute('data-re')); return; }
    if (el.hasAttribute('data-un')) { confirmUndoNota(el.getAttribute('data-un')); return; }
    if (el.hasAttribute('data-qb')) {
      var q = el.getAttribute('data-qq');
      openTxModal(null, { ticker: el.getAttribute('data-qb'), type: 'buy',
                          qty: q ? parseFloat(q) : '' });
      return;
    }
    if (el.hasAttribute('data-qs')) {
      var q2 = el.getAttribute('data-qq');
      openTxModal(null, { ticker: el.getAttribute('data-qs'), type: 'sell',
                          qty: q2 ? parseFloat(q2) : '' });
      return;
    }
    // Card click (not on a button) → drill in.
    if (el.classList.contains('cart-ucard') && !e.target.closest('button')) {
      if (el.hasAttribute('data-user')) goto('user', el.getAttribute('data-user'));
      else if (el.hasAttribute('data-acc')) goto('account', el.getAttribute('data-acc'));
    }
  });

  root.addEventListener('keydown', function(e) {
    if (e.key !== 'Enter') return;
    var card = e.target && e.target.closest ? e.target.closest('.cart-ucard') : null;
    if (card && e.target === card) {
      if (card.hasAttribute('data-user')) goto('user', card.getAttribute('data-user'));
      else if (card.hasAttribute('data-acc')) goto('account', card.getAttribute('data-acc'));
    }
  });

  // ── boot wiring (static elements) ──────────────────────────────────────
  root.querySelectorAll('dialog.cart-modal').forEach(function(m) {
    m.querySelectorAll('[data-close]').forEach(function(b) {
      b.addEventListener('click', function() { m.close(); });
    });
    // [fix 2] Click OUTSIDE the box (the backdrop) cancels — the classic
    // modal affordance, for every dialog: ➕ Novo usuário, 🏦 Nova conta,
    // ➕/✏️ Transação, ⚙️ Gerenciar and the 🗑️ confirmação. Clicks land on
    // the dialog element itself when they miss the inner form; the
    // mousedown guard keeps a text-selection drag that ends outside
    // from being read as a cancel.
    var downOnDialog = false;
    m.addEventListener('mousedown', function(e) {
      downOnDialog = (e.target === m);
    });
    m.addEventListener('click', function(e) {
      if (e.target === m && downOnDialog) m.close();
    });
  });
  $('cart-user-modal').querySelector('[data-save]').addEventListener('click', saveUser);
  $('cart-account-modal').querySelector('[data-save]').addEventListener('click', saveAccount);
  $('cart-tx-modal').querySelector('[data-save]').addEventListener('click', saveTx);
  // [v2.0.9] the aporte/retirada modal rides the same wiring.
  $('cart-fund-modal').querySelector('[data-save]').addEventListener('click', saveFund);
  // [fix 2] the 🗑️ confirmation's OK runs the stored action
  $('cart-confirm-ok').addEventListener('click', function() {
    var cb = confirmAction;
    confirmAction = null;
    $('cart-confirm-modal').close();
    if (cb) cb();
  });
  $('cart-user-name').addEventListener('keydown', function(e) {
    if (e.key === 'Enter') { e.preventDefault(); saveUser(); }
  });

  // BR masks — attached once; the modal is static in the DOM.
  brDateMask($('cart-tx-date'));
  brQtyMask($('cart-tx-qty'));
  brCents($('cart-tx-price'));
  brCents($('cart-tx-fees'));
  // [v2.0.9] the caixa modal's own pair.
  brDateMask($('cart-fund-date'));
  brCents($('cart-fund-amount'));
  ['cart-tx-ticker', 'cart-tx-account'].forEach(function(id) {
    $(id).addEventListener('input', function() { updatePosCtx(); });
  });
  // [v1.22.3] type switch flips the corp fields; the action preset
  // primes the factor input (split 2 / group 0,5 / bonus 1,1).
  // [v1.22.4] the placeholder option clears the factor — the event is
  // chosen FIRST, the factor after (the instructions explain both).
  $('cart-tx-type').addEventListener('change', function() {
    toggleCorpFields($('cart-tx-type').value === 'corp');
    updateHints();
  });
  $('cart-tx-action').addEventListener('change', function() {
    var a = $('cart-tx-action').value;
    $('cart-tx-factor').value = a === 'group' ? '0,5'
      : (a === 'bonus' ? '1,1' : (a === 'split' ? '2'
        : (a === 'inplit' ? '0,01' : '')));
    var ntEl = $('cart-tx-newticker');
    if (ntEl && a !== 'inplit') ntEl.value = '';
    // [v1.28.5] per-action visibility (qty for rights, novo ticker
    // for inplit) — reuses the corp toggle with the current type.
    toggleCorpFields($('cart-tx-type').value === 'corp');
    updateHints();
  });
  $('cart-tx-factor').addEventListener('input', updateHints);
  var ntHint = $('cart-tx-newticker');
  if (ntHint) ntHint.addEventListener('input', updateHints);
  $('cart-tx-ticker').addEventListener('input', function() {
    updatePosCtx();
    updateHints();
  });

  // [v2.0.10] 📅 The calendar twin — every .cart-date-btn opens the hidden
  // native <input type="date"> beside its masked text field (the user's
  // ask: "for 🗓️ Data, if possible, open calendar to select date"). The
  // pick writes dd/mm/aaaa back into the text input and fires its input
  // event, so the mask, the position context and the price autofetch all
  // react like a typed date. showPicker() throws when unsupported (older
  // browsers / no user gesture) — the fallback focuses + clicks the input.
  root.querySelectorAll('.cart-date-btn').forEach(function(btn) {
    var textId = btn.getAttribute('data-for');
    var textEl = $(textId);
    var pick = $(textId + '-pick');
    if (!textEl || !pick) return;
    btn.addEventListener('click', function() {
      pick.value = brToIso(textEl.value) || todayBr().split('/').reverse().join('-');
      try { pick.showPicker(); }
      catch (err) { pick.click(); pick.focus(); }
    });
    pick.addEventListener('change', function() {
      if (!pick.value) return;
      textEl.value = isoToBr(pick.value);
      // the mask + hints + price autofetch react as if typed
      textEl.dispatchEvent(new Event('input', { bubbles: true }));
    });
  });

  // [v2.0.10] 🔁 The repeat toggles — "Todo mês" reveals the day-of-month
  // (+ price mode, tx only) and the explanatory hint; "Não" hides them.
  function wireRepeatToggle(prefix, hasPriceMode) {
    var modeEl = $(prefix + '-repeat-mode');
    if (!modeEl) return;
    modeEl.addEventListener('change', function() {
      var on = modeEl.value === 'monthly';
      [$(prefix + '-repeat-day-field'),
       $(prefix + '-repeat-end-field'),
       // [v2.1.8] the dia-útil rule reveals with the monthly block
       $(prefix + '-repeat-bday-field')].forEach(function(el) {
        if (el) el.hidden = !on;
      });
      if (hasPriceMode) {
        var pe = $(prefix + '-repeat-price-field');
        if (pe) pe.hidden = !on;
      }
      var hint = $(prefix + '-repeat-hint');
      if (hint) hint.hidden = !on;
    });
    brDateMask($(prefix + '-repeat-end'));
  }
  wireRepeatToggle('cart-tx', true);
  wireRepeatToggle('cart-fund', false);

  // [v2.0.10] The ➕ Transação price autofetch — when ticker + date are
  // both set (and it's a buy/sell), the day's price fills the Preço field
  // (the user's ask: "after selecting ticker and date, get the price for
  // that asset for the date, if user wants can input new value"). Only an
  // EMPTY price is prefilled — a typed value is never clobbered; the hint
  // link re-fetches on demand.
  // [v2.0.11] Stale-response guards (openai 1.4): (a) the sequence is
  // invalidated on EVERY ticker/date/type change — including the ones
  // that early-return (an incomplete ticker, a switch to corporate
  // action) — so an in-flight response can never land for a form state
  // it no longer reflects; (b) the auto-fill re-checks that the price
  // field is STILL empty before writing — a price typed while the
  // request was pending is never clobbered (the manual 🔄 re-fetch link
  // still fills over a typed value, by explicit user intent).
  var _priceFetchSeq = 0;
  function maybeFetchPrice() {
    var m = $('cart-tx-modal');
    var seq = ++_priceFetchSeq;         // invalidate the in-flight one
    if (!m || !m.open) return;
    if ($('cart-tx-type').value === 'corp') return;
    var tk = ($('cart-tx-ticker').value || '').trim().toUpperCase();
    var iso = brToIso($('cart-tx-date').value);
    if (!tk || tk.length < 5 || !iso) return;
    var hintEl = $('cart-tx-price-hint');
    if (!hintEl) return;
    var priceEl = $('cart-tx-price');
    var empty = !String(priceEl.value || '').replace(/\D/g, '');
    var run = function() {
      api('GET', '/price?ticker=' + encodeURIComponent(tk) +
          '&date=' + encodeURIComponent(iso))
        .then(function(res) {
          if (seq !== _priceFetchSeq || !res.ok || !res.j || !res.j.ok) return;
          if (!m.open) return;          // modal closed mid-flight
          // the form may have moved on while the request was flying —
          // the response belongs to the (ticker, date) it captured.
          var tkNow = ($('cart-tx-ticker').value || '').trim().toUpperCase();
          var isoNow = brToIso($('cart-tx-date').value);
          if (tkNow !== tk || isoNow !== iso) return;
          if (res.j.price === null || res.j.price === undefined) {
            hintEl.innerHTML = '🔎 Sem preço de ' + esc(isoToBr(iso)) +
              ' para ' + esc(tk) + ' no histórico — informe o preço manualmente.';
            hintEl.hidden = false;
            return;
          }
          // auto-fill only over an EMPTY field — a price typed during
          // the request stays (openai 1.4's second half).
          if (!String(priceEl.value || '').replace(/\D/g, '')) {
            setMoney(priceEl, res.j.price);
          }
          hintEl.innerHTML = '✅ Preço de ' + esc(isoToBr(iso)) + ' (' +
            esc(res.j.source) + ') carregado — <a href="#" data-price-refetch="' +
            esc(tk) + '">buscar de novo</a> ou digite outro valor.';
          hintEl.hidden = false;
        })
        .catch(function() { /* offline — the manual field stays */ });
    };
    if (empty) {
      hintEl.innerHTML = '⏳ Buscando o preço de ' + esc(isoToBr(iso)) + '…';
      hintEl.hidden = false;
      run();
    } else {
      hintEl.innerHTML = '🔄 <a href="#" data-price-refetch="' + esc(tk) +
        '">Usar o preço de ' + esc(isoToBr(iso)) + '</a> no lugar do digitado.';
      hintEl.hidden = false;
    }
  }
  ['cart-tx-ticker', 'cart-tx-date'].forEach(function(id) {
    $(id).addEventListener('input', function() {
      clearTimeout($(id)._priceT);
      $(id)._priceT = setTimeout(maybeFetchPrice, 450);
    });
  });
  $('cart-tx-type').addEventListener('change', function() {
    // [v2.0.11] switching to a corporate action invalidates the
    // in-flight price lookup too (openai 1.4) — the old response can
    // no longer land for a form that stopped being a buy/sell.
    _priceFetchSeq++;
    var hintEl = $('cart-tx-price-hint');
    if (hintEl && $('cart-tx-type').value === 'corp') hintEl.hidden = true;
  });
  root.addEventListener('click', function(e) {
    var a = e.target && e.target.closest
      ? e.target.closest('[data-price-refetch]') : null;
    if (!a) return;
    e.preventDefault();
    // a manual re-fetch fills even a typed price
    var m = $('cart-tx-modal');
    if (!m || !m.open) return;
    var tk = ($('cart-tx-ticker').value || '').trim().toUpperCase();
    var iso = brToIso($('cart-tx-date').value);
    if (!tk || !iso) return;
    var seq = ++_priceFetchSeq;
    var hintEl = $('cart-tx-price-hint');
    hintEl.innerHTML = '⏳ Buscando…';
    hintEl.hidden = false;
    api('GET', '/price?ticker=' + encodeURIComponent(tk) +
        '&date=' + encodeURIComponent(iso))
      .then(function(res) {
        if (seq !== _priceFetchSeq || !res.ok || !res.j || !res.j.ok) return;
        if (res.j.price === null || res.j.price === undefined) {
          hintEl.innerHTML = '🔎 Sem preço de ' + esc(isoToBr(iso)) +
            ' para ' + esc(tk) + ' no histórico.';
          return;
        }
        setMoney($('cart-tx-price'), res.j.price);
        hintEl.innerHTML = '✅ Preço de ' + esc(isoToBr(iso)) + ' (' +
          esc(res.j.source) + ') carregado — edite se quiser.';
      })
      .catch(function() {});
  });

  // [v1.22.2] nota import — the file input and commit button are static
  // in the template; the preview inside is re-rendered per file.
  $('cart-import-file').addEventListener('change', function() {
    readImportFile(this.files && this.files[0]);
  });
  $('cart-import-commit').addEventListener('click', commitImport);

  // [v2.0.11 fix 1] the planilha twin — same wiring; the account
  // change re-renders the preview's Destino cell.
  $('cart-sheet-file').addEventListener('change', function() {
    readSheetFile(this.files && this.files[0]);
  });
  $('cart-sheet-commit').addEventListener('click', commitSheet);
  $('cart-sheet-account').addEventListener('change', function() {
    if (st.sheet) renderSheetPreview();
  });

  // [v2.1.4] 💳 the DARF payment dialog's own wiring (idempotent —
  // the remove/save handlers ride the dialog element).
  initIrDarfDialog();

  // [v2.1.4] 📥 THE RECEIPT RECONCILIATION — the Agenda's received
  // block's actions, delegated (the rows re-render on every load):
  // ✓ conferir opens the dialog (the actual date + amount vs the
  // expected); 🚨 não recebi marks the row missing (it stays pending
  // in the Agenda); ↩ presumir resets to the default. The default
  // semantics: everything paid is presumed received — no alarm unless
  // the user acts.
  document.body.addEventListener('click', function(e) {
    var check = e.target && e.target.closest
      ? e.target.closest('[data-prov-check]') : null;
    var missing = !check && e.target && e.target.closest
      ? e.target.closest('[data-prov-missing]') : null;
    var reset = !check && !missing && e.target && e.target.closest
      ? e.target.closest('[data-prov-reset]') : null;
    var btn = check || missing || reset;
    if (!btn) return;
    e.preventDefault();
    e.stopPropagation();
    var key = btn.getAttribute('data-prov-check') ||
              btn.getAttribute('data-prov-missing') ||
              btn.getAttribute('data-prov-reset') || '';
    if (!key) return;
    if (check) {
      st.provRcCtx = {
        key: key,
        pay: btn.getAttribute('data-pay') || '',
        net: btn.getAttribute('data-net') || ''
      };
      var dlg = $('prov-receipt-modal');
      if (!dlg) return;
      var amt = $('prov-rc-amount');
      if (amt) amt.value = st.provRcCtx.net.replace('R$ ', '');
      var dt = $('prov-rc-date');
      if (dt) dt.value = st.provRcCtx.pay
        ? fmtDate(st.provRcCtx.pay) : '';
      var nt = $('prov-rc-note');
      if (nt) nt.value = '';
      var hd = $('prov-rc-head');
      if (hd) {
        hd.innerHTML = '<div class="ir-darf-line"><span>Esperado</span><b>' +
          valNumHtml(st.provRcCtx.net) + '</b></div>' +
          '<div class="ir-darf-line"><span>Pagamento previsto</span><b>' +
          esc(st.provRcCtx.pay ? fmtDate(st.provRcCtx.pay) : '—') + '</b></div>';
      }
      var msg = $('prov-rc-msg');
      if (msg) msg.textContent = '';
      if (!dlg.open) dlg.showModal();
      return;
    }
    var payload = { key: key, status: missing ? 'missing' : '' };
    btn.disabled = true;
    api('POST', '/provents/receipt', payload)
      .then(function(res) {
        btn.disabled = false;
        if (res.ok && res.j && res.j.ok) {
          loadAgenda();
        } else {
          var em = (res.j && res.j._error) || 'Erro.';
          btn.insertAdjacentHTML('afterend',
            ' <span class="cart-err-msg">' + esc(em) + '</span>');
        }
      })
      .catch(function(err) {
        btn.disabled = false;
        btn.insertAdjacentHTML('afterend',
          ' <span class="cart-err-msg">Erro: ' + esc(err.message) + '</span>');
      });
  });
  // the conferir dialog's save — dd/mm/aaaa → ISO, the amount as typed
  // (the server parses the pt-BR forms).
  var _provRcDlg = $('prov-receipt-modal');
  if (_provRcDlg && !_provRcDlg._provRcBooted) {
    _provRcDlg._provRcBooted = true;
    var _save = $('prov-rc-save');
    if (_save) _save.addEventListener('click', function() {
      var ctx = st.provRcCtx || {};
      if (!ctx.key) return;
      var dt = ($('prov-rc-date') || {}).value || '';
      var m = dt.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
      var iso = m ? (m[3] + '-' + m[2] + '-' + m[1]) : '';
      var msg = $('prov-rc-msg');
      if (msg) msg.textContent = '';
      api('POST', '/provents/receipt', {
        key: ctx.key, status: 'confirmed', date: iso,
        amount: ($('prov-rc-amount') || {}).value || null,
        note: ($('prov-rc-note') || {}).value || ''
      }).then(function(res) {
        if (res.ok && res.j && res.j.ok) {
          var d = $('prov-receipt-modal');
          if (d && d.open) d.close();
          loadAgenda();
        } else {
          var em = (res.j && res.j._error) || 'Erro.';
          if (msg) msg.textContent = em;
        }
      }).catch(function(err) {
        if (msg) msg.textContent = 'Erro: ' + err.message;
      });
    });
  }

  // [v1.22.4] 🔍 drawer — a click OUTSIDE it (or Esc) closes. The
  // opener button [data-pd] is excluded (it re-opens); clicks inside
  // any open <dialog> are the modal's business, not the drawer's.
  document.addEventListener('click', function(e) {
    var drawer = $('cart-drawer');
    if (!drawer || drawer.hidden || !drawer.classList.contains('open')) return;
    if (drawer.contains(e.target)) return;
    if (e.target.closest && e.target.closest('[data-pd]')) return;
    if (e.target.closest && e.target.closest('dialog[open]')) return;
    closeDrawer();
  });
  document.addEventListener('keydown', function(e) {
    if (e.key !== 'Escape') return;
    if (document.querySelector('dialog[open]')) return;
    var drawer = $('cart-drawer');
    if (drawer && !drawer.hidden && drawer.classList.contains('open')) {
      closeDrawer();
    }
  });

  reload();
}

// ── [v1.21 fix 1] Painel widget — ⭐ Tickers Observados (its OWN box,
// first — it is NOT part of Minhas Carteiras) then 💼 Minhas Carteiras
// (contas observadas grouped by user, per-user subtotals — never across
// users). The old single "Minhas Carteiras" box mixed both. ─────────────
// [v2.0.18] THE ⭐ WATCH-TABLE COLUMN CATALOG — one client home for the
// column renderer + the title (the ⚙️ Gerenciar ⭐ section's column
// manager renders from the SAME list; the SERVER's _WATCH_COLUMNS
// validates + orders the persisted list, this map only paints cells).
// [v2.0.19] The watch widget's own module-level state (the widget trio
// lives at module scope — the carteira page's `st` is not ours): the
// stashed overview payload (the fundamentals re-render) + the lazy
// fundamentals map.
var WATCH_WIDGET = { ovData: null, fund: null, fundLoading: false,
                      fundError: false, sortKey: '', sortDir: 0 };

var WATCH_COLUMNS = {
  ticker:   { title: 'Ticker',          num: false },
  name:     { title: 'Nome',            num: false },
  sector:   { title: 'Setor',           num: false },
  price:    { title: 'Preço',           num: true },
  prev_close: { title: 'Fech. Anterior', num: true },
  open:     { title: 'Abertura',        num: true },
  low_day:  { title: 'Mín (dia)',       num: true },
  high_day: { title: 'Máx (dia)',       num: true },
  variation: { title: 'Var. (dia)',     num: true },
  low_52:   { title: 'Mín (52)',        num: true },
  high_52:  { title: 'Máx (52)',        num: true },
  var_52:   { title: 'Var. (52)',       num: true },
  // [v2.1.10] THE TARGET COLUMN (roadmap — the user's own number per
  // watched ticker; click the cell to edit, 🎯 when the quote reaches
  // it — settings key portfolio.watch_targets).
  target:   { title: 'Alvo',            num: true },
  // [v2.0.19] The FUNDAMENTALS block (the user's ask): P/L, LPA, P/VP,
  // VPA, ROE, ROA, ROIC, Margem Líquida, Margem EBITDA, Dividend Yield,
  // DPA, Liquidez Corrente, Liquidez Imediata, DL/EBITDA — TTM ratios
  // from the lazy /watch_fundamentals map (a "…" cell until it lands;
  // the ratios walk is heavier than the quote read and must not hold
  // the Painel's first paint).
  pl:       { title: 'P/L',             num: true,  fund: true },
  lpa:      { title: 'LPA',             num: true,  fund: true },
  p_vp:     { title: 'P/VP',            num: true,  fund: true },
  vpa:      { title: 'VPA',             num: true,  fund: true },
  roe:      { title: 'ROE',             num: true,  fund: true },
  roa:      { title: 'ROA',             num: true,  fund: true },
  roic:     { title: 'ROIC',            num: true,  fund: true },
  m_liq:    { title: 'Marg. Líq.',      num: true,  fund: true },
  m_ebitda: { title: 'Marg. EBITDA',    num: true,  fund: true },
  dy:       { title: 'Div. Yield',      num: true,  fund: true },
  dpa:      { title: 'DPA',             num: true,  fund: true },
  liq_corr: { title: 'Liq. Corrente',   num: true,  fund: true },
  liq_imed: { title: 'Liq. Imediata',   num: true,  fund: true },
  dl_ebitda:{ title: 'DL/EBITDA',       num: true,  fund: true },
};

// The ⭐ fundamentals lazy map — the cell objects {text, raw, chip}
// per (ticker, column) from /watch_fundamentals; null until it lands.
// [v2.0.20] each cell also carries the Google-Sheets LADDER chip (the
// user's own conditional-formatting schemes — the same ones the
// Comparação grid wears) applied server-side per column family.
function watchFundCellHtml(t, col) {
  var fmap = (WATCH_WIDGET.fund && WATCH_WIDGET.fund.tickers) || {};
  var f = fmap[t.ticker];
  if (!f) {
    return '<td class="val-val" title="Fundamentos ainda carregando…">' +
      '<span class="muted">…</span></td>';
  }
  if (f._error) {
    return '<td class="val-val" title="' + valEsc(f._error) + '">' +
      '<span class="muted">—</span></td>';
  }
  var cell = f[col];
  if (!cell) {
    return '<td class="val-val" title="' + valEsc(_WATCH_FUND_TIPS[col] || '') + '">' +
      '<span class="muted">—</span></td>';
  }
  // the ladder chip (solid .dpa-chip, the range in the tooltip); the
  // plain signed text when the scheme has no band for the value.
  return '<td class="val-val" title="' + valEsc(_WATCH_FUND_TIPS[col] || '') + '">' +
    (cell.chip && cell.chip.bg
      ? valChipHtml(cell.chip, cell.text)
      : valNumHtml(cell.text)) + '</td>';
}

var _WATCH_FUND_TIPS = {
  pl: 'Preço ÷ Lucro por Ação (TTM).',
  lpa: 'Lucro por Ação (TTM).',
  p_vp: 'Preço ÷ Valor Patrimonial por Ação (TTM).',
  vpa: 'Valor Patrimonial por Ação (PL ÷ ações).',
  roe: 'Retorno sobre o Patrimônio Líquido (TTM).',
  roa: 'Retorno sobre o Ativo (TTM).',
  roic: 'Retorno sobre o Capital Investido (TTM).',
  m_liq: 'Lucro Líquido ÷ Receita Líquida (TTM).',
  m_ebitda: 'EBITDA ÷ Receita Líquida (TTM).',
  dy: 'Dividendos por Ação ÷ Preço (TTM).',
  dpa: 'Dividendos por Ação nos últimos 12 meses.',
  liq_corr: 'Ativo Circulante ÷ Passivo Circulante.',
  liq_imed: 'Caixa ÷ Passivo Circulante.',
  dl_ebitda: 'Dívida Líquida ÷ EBITDA (TTM).',
};

// Fetch the fundamentals map (once per Painel session, when the
// watchlist changes, or after the server's own 15-min memo), then
// re-render the ⭐ table from the stashed overview payload (no
// refetch, no flicker).
// [v2.0.20] openai 5 + mistral K-B2 — the v2.0.19 cache lived FOREVER:
// a ticker added via ⚙️ Gerenciar ⭐ kept its "…" placeholder until a
// full reload (and the 15-min server memo expiry never re-triggered a
// fetch). The map now carries its SIGNATURE (the sorted watchlist) —
// the next render refetches when the signature or the age moved — and
// a top-level error is a FAILED load (ok:false → the honest degraded
// note + retry on the next render), never a successful empty map.
var _FUND_TTL_MS = 15 * 60 * 1000;
function ensureWatchFundamentals(needsFund) {
  if (!needsFund) return;
  var sig = (WATCH_WIDGET.ovData && WATCH_WIDGET.ovData.tickers
    ? WATCH_WIDGET.ovData.tickers.map(function(t) { return t.ticker; })
      .sort().join(',') : '');
  var stale = !WATCH_WIDGET.fund
    || (WATCH_WIDGET.fund.sig || '') !== sig
    || (Date.now() - (WATCH_WIDGET.fundAt || 0)) > _FUND_TTL_MS;
  if (WATCH_WIDGET.fundLoading || !stale) return;
  WATCH_WIDGET.fundLoading = true;
  fetch('/api/webui/portfolio/watch_fundamentals?_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(d) {
      WATCH_WIDGET.fundLoading = false;
      if (d && d.ok) {
        WATCH_WIDGET.fund = { tickers: d.tickers || {}, sig: sig };
        WATCH_WIDGET.fundAt = Date.now();
        WATCH_WIDGET.fundError = false;
      } else {
        WATCH_WIDGET.fund = null;
        WATCH_WIDGET.fundError = true;
      }
      if (WATCH_WIDGET.ovData) renderPortfolioWidget(WATCH_WIDGET.ovData);
    })
    .catch(function() {
      WATCH_WIDGET.fundLoading = false;
      WATCH_WIDGET.fund = null;
      WATCH_WIDGET.fundError = true;
    });
}

// One ⭐ row's cell for a column key — '—' for the missing values, the
// Preço keeps the band pill (the main-price-only rule), the Var. pair
// keeps the sign coloring.
function watchCellHtml(t, col) {
  if (WATCH_COLUMNS[col] && WATCH_COLUMNS[col].fund) {
    return watchFundCellHtml(t, col);
  }
  if (col === 'ticker') {
    return '<td class="cart-tk"><a href="/webui/company/' +
      encodeURIComponent(t.ticker) + '">' + tkPillHtml(t.ticker) + '</a></td>';
  }
  if (col === 'name') {
    return '<td class="cart-name" title="' + esc(t.name) + '">' + esc(t.name) + '</td>';
  }
  if (col === 'sector') {
    return t.sector
      ? '<td class="cart-sector" title="' + esc(t.sector) + '">' + esc(t.sector) + '</td>'
      : '<td class="cart-sector"><span class="muted">—</span></td>';
  }
  if (col === 'price') {
    return '<td class="val-val">' + (t.price_pill
      ? homePricePill(t.price_pill, t.price)
      : valNumHtml(t.price)) + '</td>';
  }
  if (col === 'variation' || col === 'var_52') {
    var v = col === 'variation' ? t.variation : t.var_52;
    var cls = v && v.charAt(0) === '-' ? 'val-neg'
            : (v && v.charAt(0) === '+' ? 'val-pos' : 'val-zero');
    return '<td class="val-val">' + (v
      ? '<span class="' + cls + '">' + esc(v) + '</span>'
      : '<span class="muted">—</span>') + '</td>';
  }
  // [v2.1.10] THE TARGET CELL: the user's own number, editable in
  // place (click → prompt → PUT settings → reload), with 🎯 when the
  // quote reaches it and the distance beside (green when the price
  // is at/above the target, red when it still has to climb).
  // [v2.1.12] openai's ⭐ Alvo direction: the target owns a SIDE —
  // ↑ acima (a sell target: hits when the price RISES to it) /
  // ↓ abaixo (a buy target: hits when the price FALLS to it). The
  // arrow rides beside the number; the distance colors by HIT, not
  // by sign (a buy target below reads red while the price is still
  // above it, exactly like a sell target above reads red below).
  if (col === 'target') {
    if (t.target_br == null) {
      return '<td class="val-val watch-target-cell" data-wt="' +
        esc(t.ticker) + '" title="Definir preço-alvo de ' + esc(t.ticker) +
        ' — clique para editar">+ alvo</td>';
    }
    var d = t.target_dist_pct;
    var arrow = t.target_dir === 'abaixo' ? ' ↓' : ' ↑';
    var dCls = t.target_hit ? 'val-pos' : 'val-neg';
    return '<td class="val-val watch-target-cell" data-wt="' + esc(t.ticker) +
      '" title="Alvo ' + esc(t.target_br) + (t.target_dir === 'abaixo'
        ? ' ABAIXO (compra: acende quando a cotação CAIR até o alvo)'
        : ' ACIMA (venda: acende quando a cotação SUBIR até o alvo)') +
      ' · cotação ' + esc(t.price || '—') + ' (' + (d || '—') +
      ') — clique para editar">' +
      (t.target_hit ? '<span class="val-pos">🎯</span> ' : '') +
      valNumHtml(t.target_br) +
      '<span class="muted" style="font-size:10px">' + arrow + '</span>' +
      (d ? ' <span class="' + dCls + '" style="font-size:10px">' + esc(d) + '</span>' : '') +
      '</td>';
  }
  // the plain numeric columns — Fech. Anterior, Abertura, Mín/Máx (dia/52)
  var val = t[col];
  return '<td class="val-val">' + (val ? valNumHtml(val)
    : '<span class="muted">—</span>') + '</td>';
}

function loadPortfolioWidget(force) {
  var box = document.getElementById('home-portfolio');
  if (!box || (box._booted && !force)) return;
  box._booted = true;
  fetch('/api/webui/portfolio/overview?_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(d) {
      if (!d || d._error || !d.has_data) { box.innerHTML = ''; return; }
      renderPortfolioWidget(d);
    })
    .catch(function() { /* the box stays hidden on failure */ });
}

// [v2.0.19] The render extracted: the ⭐ FUNDAMENTALS lazy map lands
// AFTER the first paint and re-renders from the STASHED payload (no
// refetch, no flicker) — the ratios walk must not hold the Painel.
function renderPortfolioWidget(d) {
  var box = document.getElementById('home-portfolio');
  if (!box) return;
  WATCH_WIDGET.ovData = d;
  {
      // [v2.0.18] The resolved COLUMN order (home.watch_columns — the
      // ⚙️ Gerenciar ⭐ section owns it); the payload's own catalog
      // wins when the server speaks, the client map is the fallback.
      var cols = d.watch_columns
        ? d.watch_columns.filter(function(c) { return WATCH_COLUMNS[c]; })
        : Object.keys(WATCH_COLUMNS);
      if (!cols.length) cols = Object.keys(WATCH_COLUMNS);
      var html = '';

      // ⭐ Tickers observados — own box, FIRST.
      // [v1.28.3] the ⭐ Máx/Mín 52 sem columns join the table ("add
      // more info like max and min 52 weeks") and "Gerenciar" opens
      // the ⚙️ box IN the Painel (data-hm-open="watch" → the modal's ⭐
      // section) — the old link detoured through /webui/carteira
      // ("clicking from painel Gerenciar goes to …/carteira / it should
      // open a management box to do it in painel, not in carteira").
      // [v2.0.18] The table renders from the home.watch_columns order
      // — "add after the column Preço, Fechamento Anterior (display
      // Fech. Anterior) and Abertura" + "also make ⚙️ Gerenciar ⭐
      // management of only this box, to add, remove and organize the
      // columns". Every min/max stays PLAIN (the main-price-only
      // rule — only the Preço wears the band pill).
      if (d.tickers && d.tickers.length) {
        html += '<div class="cart-widget"><div class="cart-widget-head"><h2>⭐ Tickers Observados' +
          (d.session_date ? ' <span class="cart-widget-sub">· pregão ' + esc(d.session_date) + '</span>' : '') +
          '</h2><button type="button" class="cart-widget-link hm-open-btn" data-hm-open="watch">⚙️ Gerenciar ⭐</button></div>';
        if (d.quotes_note) html += '<div class="home-note">' + esc(d.quotes_note) + '</div>';
        // [v2.0.20] The honest degraded note when the lazy fundamentals
        // map FAILED (openai 5 — a failed load is not an empty map):
        // the retry rides the next render (the ⚙️ save or a refresh).
        if (WATCH_WIDGET.fundError) {
          html += '<div class="home-note">⚠️ Fundamentos indisponíveis ' +
            'agora — as colunas de fundamentos tentam de novo na ' +
            'próxima atualização.</div>';
        }
        // [v2.0.20] EVERY column is CLICK-SORTABLE (the user's ask —
        // "make all the columns sortable") and the header is
        // DRAGGABLE to reorder (the user's ask — "make columns able
        // to grab and drag columns to organize columns as well"):
        // click = sort (numeric via the raw values — the PT-BR string
        // sort was the transações bug's exact class), drag = the
        // column order (home.watch_columns — the same list the ⚙️ box
        // owns, one immediate save).
        var sortKey = WATCH_WIDGET.sortKey;
        var sortDir = WATCH_WIDGET.sortDir;
        html += '<div class="cart-table-wrap"><table class="val-table cart-watch-table"><thead><tr>' +
          cols.map(function(c) {
            var arrow = '';
            if (sortKey === c) {
              arrow = sortDir > 0 ? ' <span class="wsort-arrow">▲</span>'
                                 : ' <span class="wsort-arrow">▼</span>';
            }
            return '<th' + (WATCH_COLUMNS[c].num ? ' class="th-num"' : '') +
              ' data-wcol="' + esc(c) + '" draggable="true"' +
              ' title="Clique = ordenar · arraste = mover a coluna"' +
              '>' + esc(WATCH_COLUMNS[c].title) + arrow + '</th>';
          }).join('') + '</tr></thead><tbody>' +
          watchSortedRows(d.tickers, cols).map(function(t) {
            return '<tr>' + cols.map(function(c) {
              return watchCellHtml(t, c);
            }).join('') + '</tr>';
          }).join('') + '</tbody></table></div></div>';
      }

      // 💼 Minhas Carteiras — contas observadas, grouped by user.
      if (d.groups && d.groups.length) {
        html += '<div class="cart-widget"><div class="cart-widget-head"><h2>💼 Minhas Carteiras' +
          (d.session_date ? ' <span class="cart-widget-sub">· pregão ' + esc(d.session_date) + '</span>' : '') +
          '</h2><a class="cart-widget-link" href="/webui/carteira">Abrir carteira →</a></div>';
        if (d.quotes_note) html += '<div class="home-note">' + esc(d.quotes_note) + '</div>';
        d.groups.forEach(function(g) {
          html += '<div class="cart-widget-block"><h3>👤 ' + esc(g.user) + '</h3>' +
            '<table class="val-table"><thead><tr><th>Conta</th>' +
            '<th class="th-num">Patrimônio</th><th class="th-num">Lucro $</th>' +
            '<th class="th-num">Lucro %</th></tr></thead><tbody>';
          (g.accounts || []).forEach(function(a) {
            var pct = a.profit_pct;
            var cls = pct && pct.charAt(0) === '-' ? 'val-neg'
                    : (pct && pct.charAt(0) === '+' ? 'val-pos' : 'val-zero');
            // [v2.0.18] The blank-account fix's honest tail: an account
            // whose value is legitimately incomplete (a held ticker
            // the synced cotahist doesn't cover yet — e.g. a brand-new
            // code from an inplit before the next sync) reads a muted
            // "—" with the sync hint, NEVER a blank cell (the user's
            // report: "data on painel for this account is blank").
            var missVal = '<span class="muted" title="' +
              'Sem cotação para um dos ativos — sincronize a fonte cotahist' +
              '">—</span>';
            html += '<tr class="cart-wrow" data-acc="' + esc(a.id) + '" ' +
              'title="Abrir esta conta na Carteira">' +
              '<td class="cart-name" title="' + esc(a.label) + '">' + esc(a.label) + '</td>' +
              '<td class="val-val">' + (a.value ? valNumHtml(a.value) : missVal) + '</td>' +
              // [v2.0.20] Lucro $ reads the signed colors (the user's ask:
              // "negative values red, make positive value green as well
              // and no need to have + to positive values") — the '+' the
              // server signed for the color test is stripped here.
              '<td class="val-val">' + (a.profit ? valSignedCellHtml(a.profit) : missVal) + '</td>' +
              '<td class="val-val">' + (pct ? '<span class="' + cls + '">' + esc(pct) + '</span>' : missVal) + '</td></tr>';
          });
          if (g.subtotal) {
            var s = g.subtotal;
            var scls = s.profit_pct && s.profit_pct.charAt(0) === '-' ? 'val-neg'
                     : (s.profit_pct && s.profit_pct.charAt(0) === '+' ? 'val-pos' : 'val-zero');
            // [v2.0.18] the same honest "—" on an incomplete subtotal
            var sMiss = '<span class="muted">—</span>';
            html += '<tr class="cart-subrow">' +
              '<td class="cart-name">Σ ' + esc(s.label) + '</td>' +
              '<td class="val-val">' + (s.value ? valNumHtml(s.value) : sMiss) + '</td>' +
              '<td class="val-val">' + (s.profit ? valSignedCellHtml(s.profit) : sMiss) + '</td>' +
              '<td class="val-val">' + (s.profit_pct ? '<span class="' + scls + '">' + esc(s.profit_pct) + '</span>' : sMiss) + '</td></tr>';
          }
          html += '</tbody></table></div>';
        });
        html += '</div>';
      }

      box.innerHTML = html;
      // [v2.1.10] THE TARGET EDIT (the Alvo column's own click): one
      // prompt, one settings PUT (portfolio.watch_targets), one widget
      // reload — the user's own number, right in the cell. An empty
      // answer REMOVES the target.
      // [v2.1.12] openai's ⭐ Alvo direction: a SECOND prompt takes the
      // SIDE — acima (vender quando SUBIR até o alvo) / abaixo
      // (comprar quando CAIR até o alvo); Enter accepts the inferred
      // default (the target vs the current close). The settings value
      // is {price, dir}; a bare number (legacy) still reads fine.
      box.querySelectorAll('.watch-target-cell').forEach(function(td) {
        td.addEventListener('click', function(ev) {
          ev.stopPropagation();
          var tk = td.getAttribute('data-wt');
          if (!tk) return;
          var row = (WATCH_WIDGET.ovData && WATCH_WIDGET.ovData.tickers || [])
            .filter(function(t) { return t.ticker === tk; })[0];
          var cur = row && row.target_raw != null ? String(row.target_raw) : '';
          var curDir = row && row.target_dir || null;
          var ans = window.prompt('Preço-alvo de ' + tk +
            ' (vazio = remover o alvo):', cur);
          if (ans === null) return;           // cancelled — no change
          var map = {};
          (WATCH_WIDGET.ovData && WATCH_WIDGET.ovData.tickers || [])
            .forEach(function(t) {
              if (t.target_raw != null && t.target_raw > 0)
                map[t.ticker] = t.target_dir
                  ? {price: t.target_raw, dir: t.target_dir}
                  : t.target_raw;
            });
          var v = String(ans).trim().replace(',', '.');
          if (v === '') { delete map[tk]; }
          else {
            var n = parseFloat(v);
            if (!isFinite(n) || n <= 0) {
              alert('Valor inválido — informe um número positivo (ex.: 38,50).');
              return;
            }
            // the SIDE — the inferred default rides the prompt
            var px = row && row.price_raw;
            var defDir = (curDir || (px != null
              ? (n >= px ? 'acima' : 'abaixo') : 'acima'));
            var ans2 = window.prompt('O alvo de ' + tk + ' é para ONDE?\n' +
              'acima = vender quando a cotação SUBIR até R$ ' +
              String(n).replace('.', ',') + '\n' +
              'abaixo = comprar quando a cotação CAIR até R$ ' +
              String(n).replace('.', ','), defDir);
            if (ans2 === null) return;        // cancelled — no change
            var dir = String(ans2).trim().toLowerCase();
            if (!dir) dir = defDir;
            // acima / cima / c / a-c… → acima · abaixo / baixo / b / ab… → abaixo
            if (dir === 'abaixo' || dir === 'baixo' || dir === 'b'
              || dir === 'ab') dir = 'abaixo';
            else if (dir === 'acima' || dir === 'cima' || dir === 'c'
              || dir === 'ac') dir = 'acima';
            else dir = defDir;
            map[tk] = {price: n, dir: dir === 'abaixo' ? 'abaixo' : 'acima'};
          }
          fetch('/api/webui/settings', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ 'portfolio.watch_targets': map }),
          }).then(function(r) { return r.json(); }).then(function(j) {
            if (j && j.errors && j.errors['portfolio.watch_targets']) {
              alert('Erro: ' + j.errors['portfolio.watch_targets']);
              return;
            }
            loadPortfolioWidget(true);
          }).catch(function() {
            alert('Erro ao salvar o alvo — tente de novo.');
          });
        });
      });
      box.querySelectorAll('[data-acc]').forEach(function(tr) {
        tr.addEventListener('click', function() {
          // [fix 2] ONE-SHOT deep link: entering Carteira via the
          // sidebar always lands on 👥 Usuários now — only this click
          // drills straight into the account (sessionStorage key,
          // consumed by readLevel on the next boot).
          try {
            sessionStorage.setItem('webui_carteira_goto',
              'account:' + tr.getAttribute('data-acc'));
          } catch (err) {}
          window.location.href = '/webui/carteira';
        });
      });
      // [v2.0.20] The ⭐ header wiring — CLICK sorts (numeric by the
      // raw values; the arrow rides the th), DRAG reorders the columns
      // (live during the dragover, one immediate save on the drop —
      // the same home.watch_columns list the ⚙️ box owns).
      var watchTable = box.querySelector('.cart-watch-table');
      if (watchTable) {
        watchTable.querySelectorAll('th[data-wcol]').forEach(function(th) {
          th.addEventListener('click', function() {
            var c = th.getAttribute('data-wcol');
            if (!c) return;
            if (WATCH_WIDGET.sortKey === c) {
              WATCH_WIDGET.sortDir = -WATCH_WIDGET.sortDir;
            } else {
              WATCH_WIDGET.sortKey = c;
              WATCH_WIDGET.sortDir = -1;   // newest/highest first
            }
            renderPortfolioWidget(WATCH_WIDGET.ovData);
          });
          th.addEventListener('dragstart', function(e) {
            _wcolDrag = th;
            try {
              e.dataTransfer.effectAllowed = 'move';
              e.dataTransfer.setData('text/plain',
                th.getAttribute('data-wcol') || '');
            } catch (err) { /* IE-era guard */ }
          });
          th.addEventListener('dragend', function() { _wcolDrag = null; });
          th.addEventListener('dragover', function(e) {
            if (!_wcolDrag || _wcolDrag === th) return;
            e.preventDefault();
            // live reorder: the dragged header previews the drop
            var r = th.getBoundingClientRect();
            var after = (e.clientX - r.left) > r.width / 2;
            if (after && th.nextElementSibling !== _wcolDrag) {
              th.parentNode.insertBefore(_wcolDrag, th.nextElementSibling);
            } else if (!after && th.previousElementSibling !== _wcolDrag) {
              th.parentNode.insertBefore(_wcolDrag, th);
            }
          });
          th.addEventListener('drop', function(e) {
            if (!_wcolDrag) return;
            e.preventDefault();
            var order = [];
            watchTable.querySelectorAll('th[data-wcol]').forEach(function(h) {
              var k = h.getAttribute('data-wcol');
              if (k) order.push(k);
            });
            _wcolDrag = null;
            if (order.length) {
              // the DOM order becomes the saved column order (the
              // stashed payload carries it for the re-render)
              WATCH_WIDGET.ovData.watch_columns = order;
              fetch('/api/webui/settings', {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ 'home.watch_columns': order })
              })
                .then(function(r) { return r.json(); })
                .then(function(j) {
                  painelOrderMsg(j && j.ok
                    ? '✅ Ordem das colunas salva'
                    : '⚠️ Não foi possível salvar a ordem das colunas');
                })
                .catch(function() {
                  painelOrderMsg('⚠️ Erro de rede ao salvar a ordem');
                });
              renderPortfolioWidget(WATCH_WIDGET.ovData);
            }
          });
        });
      }
      // [v2.0.19] The ⭐ fundamentals lazy fetch — only when a
      // fundamentals column is actually enabled; the re-render rides
      // the stashed payload when the map lands.
      ensureWatchFundamentals(cols.some(function(c) {
        return WATCH_COLUMNS[c] && WATCH_COLUMNS[c].fund;
      }));
  }
}

// [v2.0.20] The ⭐ column-drag state (module scope — the header's
// dragstart sets it, the drop commits).
var _wcolDrag = null;

// [v2.0.20] The ⭐ rows in the SORTED order — numeric sorts read the
// RAW values the payload ships (never the PT-BR strings: "9,90" above
// "10,05" was the transações bug's exact class); the text columns
// (Ticker/Nome/Setor) sort locale-aware; nulls always LAST in both
// directions (a missing cell is not "smaller", it is absent).
function watchSortedRows(rows, cols) {
  var key = WATCH_WIDGET.sortKey;
  var dir = WATCH_WIDGET.sortDir;
  if (!key || !dir || !WATCH_COLUMNS[key]) return rows;
  var fmap = (WATCH_WIDGET.fund && WATCH_WIDGET.fund.tickers) || {};
  var isFund = !!WATCH_COLUMNS[key].fund;
  var isText = !WATCH_COLUMNS[key].num;
  function val(t) {
    if (isFund) {
      var cell = (fmap[t.ticker] || {})[key];
      return cell ? (typeof cell.raw === 'number' ? cell.raw : null) : null;
    }
    if (isText) return String(t[key] || '');
    return typeof t[key + '_raw'] === 'number' ? t[key + '_raw'] : null;
  }
  var out = rows.slice().sort(function(a, b) {
    var va = val(a), vb = val(b);
    if (isText) {
      return dir * va.localeCompare(vb, 'pt-BR', { sensitivity: 'base' });
    }
    if (va === null && vb === null) return 0;
    if (va === null) return 1;      // nulls LAST, always
    if (vb === null) return -1;
    return dir * (va - vb);
  });
  return out;
}

// ═════════════════════════════════════════════════════════════════════════
// ── [v1.28.3] ⚙️ Gerenciar Painel — the settings box ─────────────────────
// The icon in the Painel's TOP-RIGHT corner ("make management box with
// icon in the top right corner to settle painel settings") opens a modal
// with the three managed things:
//   📊 KPIs de tickers   home.ticker_kpis — arrange (⠿) / add / remove,
//                        ANY share-like instrument (ações, FIIs, ETFs,
//                        BDRs) — the quote cards render in their OWN
//                        medium-sized grid between the macro KPIs and
//                        the rankings.
//   📈 KPIs macro       [v1.28.3] home.kpis — the FIRST set (the
//                        small boxes): which catalog entries show and in
//                        what ORDER, with the hidden options below (+
//                        to add) — the Mercado families' new KPIs live
//                        there (CDI, Meta Selic, INPC, Poupança).
//   🃏 Cards de ranking  home.cards — which boxes show (☑) and in what
//                        ORDER; the hidden ones wait below with a
//                        + to come back.
//   [v2.1.2] THE ▲▼ ARE GONE from the four widget sections (the grid
//                        owns the positions — drag the cards there);
//                        the ⭐ TABLE's columns keep their own arrows
//                        (a table column IS a 1-D order).
//   ⭐ Tickers Observados the watchlist — managed IN the Painel now (the
//                        old "Gerenciar" link detoured through Carteira).
// Every mutation saves IMMEDIATELY (the carteira manage-modal precedent
// — no dirty-state concept) and the Painel reloads behind the modal:
// _homeReq is reset so loadHomeData() refetches, and the memo key on
// the server (kpis + ticker_kpis + cards) busts the 60s payload cache.
// ═════════════════════════════════════════════════════════════════════════
var _HM_TICKER_RE = /^[A-Z][A-Z0-9]{3,5}\d{1,2}[A-Z]?$/;   // validators.TICKER_RE [v1.28.6] — stem digits are legal (B3SA3, A1MD34)

function initHomeManage() {
  var btn = document.getElementById('home-manage-btn');
  var dlg = document.getElementById('home-manage-modal');
  if (!btn || !dlg || dlg._booted) return;
  dlg._booted = true;

  // [v2.1.0] THE GRID STATE — st.layout is the flat widget truth (the
  // saved painel.layout, or the server's resolved seed when unset); the
  // three legacy per-section lists (st.kpiKeys / st.kpis / st.cards)
  // and the NEW st.alerts are DERIVED views (the layout's per-section
  // slices, in flat order) the box's rows read and mutate — every
  // mutation rebuilds the layout (the widths/heights preserved per id)
  // through the same packer the grid drag uses, then saves
  // painel.layout.
  // [v2.1.1] THE DEAD-MUTATION BUG IS FIXED (the user's report:
  // "▲▼🗑️ commands do not work, cant delete widget nor add new ones to
  // painel from Ocultos" — every command was a no-op): render() used
  // to RE-DERIVE the four lists from st.layout at the START of every
  // render, which REVERTED the mutated lists before saveLayout() read
  // them — ▲▼ moved the entry, render() undid it, the save stored the
  // unchanged layout. The derivation now runs ONCE per load (in
  // loadState); render() only paints. syncLayoutFromLists also keeps
  // the SAVED FLAT ORDER now (minimax 1 — it regrouped the families
  // macro → ticker → ranking → alert, silently destroying any
  // cross-section drag order on the next ⚙️ save): it walks st.layout
  // keeping the ids still present, appending the newly added ones at
  // the end. And saveLayout PUTs the three LEGACY SLICES alongside
  // the layout (mistral L-O1 — the seed stays fresh: delete
  // painel.layout = reset to what you see, not to a months-old order).
  var st = { layout: [], kpiKeys: [], kpis: [], cards: [], alerts: [],
             catalog: [], kpiCatalog: [], alertCatalog: [],
             watch: [], watchCols: [], loaded: false, loadError: false,
             _lastSaved: [] };

  function msg(text) {
    var el = document.getElementById('home-manage-msg');
    if (el) el.textContent = text || '';
  }

  function refreshPainel() {
    // settings changed → the memo key changed → force the refetch
    _homeReq = null;
    loadHomeData();
    loadPortfolioWidget(true);
  }

  // [v2.1.1] Derive the four section views from the flat layout —
  // ONCE PER LOAD (never inside render: the v2.1.0 render()-derives
  // bug reverted every ▲▼🗑️+ mutation before the save read it).
  function deriveLists() {
    if (!(st.layout && st.layout.length)) return;
    var cut = function(prefix) {
      return st.layout.filter(function(e) {
        return e.id && e.id.indexOf(prefix) === 0;
      }).map(function(e) {
        return e.id.slice(prefix.length);
      });
    };
    st.kpiKeys = cut('macro:');
    st.kpis = cut('ticker:');
    st.cards = cut('ranking:');
    st.alerts = cut('alert:');
  }

  // The layout's saved width/height for an id (preserved across
  // moves — a dragged card keeps its buckets) with the family default
  // for a new id (macro → small/1; ticker/ranking/alert → medium,
  // ticker 3 / ranking 6 / alert 3 rows).
  function widthFor(id) {
    var dflt = id.indexOf('macro:') === 0 ? 'small' : 'medium';
    for (var i = 0; i < st.layout.length; i++) {
      if (st.layout[i] && st.layout[i].id === id) {
        return st.layout[i].width || dflt;
      }
    }
    return dflt;
  }

  function heightFor(id) {
    // [v2.1.1 · the ratio rework] the human-unit height (1 linha = 92px,
    // 0,5 steps — the ⚙️ select's own language): the family defaults
    // carry the user's ratio sheet — macro 1 · ticker 3 · ranking 4,5 ·
    // alert 2 (the ranking's "extra space for top 10" is gone).
    // [v2.1.10] the per-KEY alert heights mirror the server's
    // _ALERT_KEY_HEIGHT: the two 📅-shaped bodies (🔥 heatmap + 💼
    // resumo) ride 3 like the tabbed cards, the compact ⚠️ pair rides 2.
    var ALERT_H = { prov: 3, prov_last: 3, div_heat: 3, port: 3 };
    var dflt = id.indexOf('macro:') === 0 ? 1 :
      (id.indexOf('ranking:') === 0 ? 4.5 :
       (id.indexOf('alert:') === 0
         ? (ALERT_H[id.slice(6)] || 2) : 3));
    for (var i = 0; i < st.layout.length; i++) {
      if (st.layout[i] && st.layout[i].id === id) {
        var h = parseFloat(st.layout[i].height);
        if (isFinite(h) && h >= 1 && h <= 9) return Math.round(h * 2) / 2;
      }
    }
    return dflt;
  }

  // Rebuild the flat layout from the derived lists — [v2.1.1] the
  // SECTION-SLOT REFILL (both reviews' answers at once):
  // · minimax 1 — the v2.1.0 version CONCATENATED the four families
  //   (macro → ticker → ranking → alert), so the next ⚙️ save silently
  //   destroyed any cross-section drag arrangement. Now: walk the
  //   SAVED flat order; every SECTION SLOT refills with the section's
  //   next member in the list's CURRENT order — a 🗑️/＋/⠿ reorder
  //   applies IN PLACE, the cross-section arrangement preserved.
  // · the E2E catch — the slot refill is also what makes a ⚙️ reorder
  //   VISIBLE on the grid (the mutation used to write only the legacy
  //   slice; the flat layout kept the old order and the Painel never
  //   moved).
  // Newly added ids (the Ocultos + buttons, the add input) ride at the
  // END of the flat order; removed ids never emit.
  // [v2.1.2] THE RESET BUG (the user's report: "every time i add new
  // widget, the entire grid resets, so i have to rearrange everything
  // again"): the old rebuild zeroed EVERY entry's row/col and packed
  // first-fit — one ➕ and the whole hand-built arrangement was gone.
  // The rebuild now PRESERVES each id's SAVED position (posOf below)
  // and packs with keepPositions — placed widgets keep their spots,
  // the NEW id rides unplaced (row/col 0) and flows into the FIRST
  // FREE cell. A removed widget leaves its hole behind (nothing else
  // moves); a re-added one comes back at the first free slot.
  function syncLayoutFromLists() {
    var queues = {
      'macro': st.kpiKeys.map(function(k) { return 'macro:' + k; }),
      'ticker': st.kpis.map(function(tk) { return 'ticker:' + tk; }),
      'ranking': st.cards.map(function(c) { return 'ranking:' + c; }),
      'alert': st.alerts.map(function(a) { return 'alert:' + a; }),
    };
    var want = {};   // id → true, from the four live lists
    Object.keys(queues).forEach(function(sec) {
      queues[sec].forEach(function(id) { want[id] = true; });
    });
    // the saved positions per id — the WHOLE point of this round: an
    // add/remove/reorder in the ⚙️ box must never move a placed card.
    // [v2.1.5 · F4] the entry's OPTS ride the map too (the rebuild below
    // re-creates every entry from scratch; without this a ⚙️ order
    // mutation would silently drop a saved opts.rows).
    var posOf = {};
    (st.layout || []).forEach(function(e) {
      if (e && e.id) {
        posOf[e.id] = { row: e.row || 0, col: e.col || 0,
                        opts: e.opts || null };
      }
    });
    var next = { macro: 0, ticker: 0, ranking: 0, alert: 0 };
    var entries = [];
    var seen = {};
    function pushEntry(id) {
      if (seen[id]) return;
      seen[id] = true;
      var pos = posOf[id] || { row: 0, col: 0 };
      var entry = {
        id: id,
        section: (id.split(':', 2)[0]) || 'macro',
        row: pos.row, col: pos.col,
        width: widthFor(id),
        height: heightFor(id),
      };
      // [v2.1.5 · F4] the opts ride the rebuilt entry, the same way
      // row/col do (posOf above).
      if (pos.opts) entry.opts = pos.opts;
      entries.push(entry);
    }
    // PASS 1 — the saved flat order's SLOTS refill with each section's
    // next member (the in-place reorder).
    st.layout.forEach(function(e) {
      if (!e || !e.id) return;
      var sec = (e.id.split(':', 2)[0]) || 'macro';
      var q = queues[sec];
      if (!q) return;
      while (next[sec] < q.length && seen[q[next[sec]]]) next[sec] += 1;
      if (next[sec] < q.length) pushEntry(q[next[sec]]);
    });
    // PASS 2 — the newly added ids (not covered by any slot) ride at
    // the END of the flat order.
    Object.keys(queues).forEach(function(sec) {
      queues[sec].forEach(function(id) { pushEntry(id); });
    });
    st.layout = packPainelLayout(entries, homeGridCols(), true);
  }

  // [v2.1.5 · F3] THE TOOLBAR'S OWN HELPERS — clone/validate/body-build
  // for the reset · undo · copy · paste row (rendered at the top of
  // render()): a shallow per-entry clone (the entries' opts are never
  // mutated in place — only replaced, so the shared reference is safe),
  // the paste VALIDATOR (the JSON must parse into an array of objects
  // each with a non-empty string `id` and a `section` in the four
  // families; the kept keys are exactly the layout entry's own —
  // {id, section, row, col, width, height, opts}; bad entries are
  // ignored one by one, nothing valid = null), and the PUT body builder
  // (painel.layout + the three legacy slices derived from it —
  // painelDragCommit's own shape: every layout-level write keeps the
  // seed fresh too).
  function cloneLayout(src) {
    return (src || []).map(function(x) {
      var c = {};
      for (var k in x) c[k] = x[k];
      return c;
    });
  }

  function parseLayoutJson(text) {
    var arr;
    try { arr = JSON.parse(String(text || '')); } catch (err) { return null; }
    if (!Array.isArray(arr)) return null;
    var families = { macro: true, ticker: true, ranking: true, alert: true };
    var out = [];
    arr.forEach(function(x) {
      if (!x || typeof x !== 'object') return;
      var id = typeof x.id === 'string' ? x.id : '';
      var sec = typeof x.section === 'string' ? x.section : '';
      if (!id || !families[sec]) return;
      // the id's own prefix is the truth (painelDragCommit's rule) — a
      // hand-edited section that disagrees with the id loses.
      var pre = id.split(':', 2)[0];
      if (families[pre]) sec = pre;
      var entry = {
        id: id,
        section: sec,
        row: parseInt(x.row, 10) || 0,
        col: parseInt(x.col, 10) || 0,
        width: x.width,
        height: x.height,
      };
      if (x.opts && typeof x.opts === 'object') entry.opts = x.opts;
      out.push(entry);
    });
    return out.length ? out : null;
  }

  function legacyBody(layout) {
    return {
      'painel.layout': layout,
      'home.kpis': layout.filter(function(x) {
        return x.id.indexOf('macro:') === 0;
      }).map(function(x) { return x.id.slice(6); }),
      'home.ticker_kpis': layout.filter(function(x) {
        return x.id.indexOf('ticker:') === 0;
      }).map(function(x) { return x.id.slice(7); }),
      'home.cards': layout.filter(function(x) {
        return x.id.indexOf('ranking:') === 0;
      }).map(function(x) { return x.id.slice(8); }),
    };
  }

  // [v2.1.0] saveLayout PUTs the flat painel.layout (the widget truth)
  // + the ⭐ table's column list; the three legacy lists SUNSET (they
  // stay readable for the seed — delete painel.layout and the Painel
  // re-seeds from them).
  // [v2.1.1] …but the legacy slices SAVE TOO (mistral L-O1): they stay
  // the SEED, and a seed that never updates would resurrect a
  // months-old order on reset. The derived slices are one PUT away.
  // TWO SAVE PATHS now: saveLayout() = the ORDER mutations (▲▼ · 🗑️ ·
  // the Ocultos + · the checkboxes · the box's own ⠿ drags — the flow
  // rebuild through syncLayoutFromLists); putLayout() = the SIZE
  // changes and the ⭐ COLUMN edits (the positions and the order stay
  // EXACTLY as they are — a size tweak or a ⭐ column reorder never
  // re-arranges a hand-built grid: the minimax-1 class, answered).
  function putLayout() {
    // [v2.1.1 · the ratio rework] A FRESH grid (no saved layout yet)
    // must never save an EMPTY painel.layout on a size change: st.layout
    // only fills through the order mutations' rebuild, so the first
    // thing a fresh user does being a width/height select would have
    // PUT [] (reads "unset" — harmless, but the size was never saved
    // either). Rebuild the flat layout from the live lists first (the
    // seed's own order — row/col 0 flow at the live column count).
    if (!(st.layout && st.layout.length)) {
      syncLayoutFromLists();
    }
    // [v2.1.5 · F3] THE ONE-LEVEL UNDO PUSH: the PRE-CHANGE truth is
    // the last server-agreed layout (st._lastSaved — the ⚙️ mutations
    // write st.layout BEFORE saving, so st.layout itself is already
    // the NEW arrangement by the time it reaches here); after the push
    // the marker advances to what THIS save writes, so the next change
    // undoes back to exactly this point. Every ⚙️ save flows through
    // here (order · sizes · linhas · columns) — one push point, one
    // contract.
    window.__pnlPushUndo(st._lastSaved || st.layout);
    st._lastSaved = cloneLayout(st.layout);
    fetch('/api/webui/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        'painel.layout': st.layout,
        'home.watch_columns': st.watchCols,
        'home.kpis': st.kpiKeys,
        'home.ticker_kpis': st.kpis,
        'home.cards': st.cards,
      }),
    })
      .then(function(r) { return r.json(); })
      .then(function(j) {
        if (!j || !j.ok) {
          msg((j && j.errors &&
               (j.errors['painel.layout'] || j.errors['home.watch_columns'])) ||
              'Erro ao salvar.');
          return;
        }
        msg('✅ Salvo');
        refreshPainel();
      })
      .catch(function() { msg('Erro ao salvar.'); });
  }

  function saveLayout() {
    syncLayoutFromLists();
    putLayout();
  }

  function title(key) {
    for (var i = 0; i < st.catalog.length; i++) {
      if (st.catalog[i].key === key) return st.catalog[i].title;
    }
    return key;
  }

  // [v1.28.3] the macro-KPI catalog lookup (📈)
  function kpiTitle(key) {
    for (var i = 0; i < st.kpiCatalog.length; i++) {
      if (st.kpiCatalog[i].key === key) return st.kpiCatalog[i].title;
    }
    return key;
  }

  // [v2.1.2] THE ARROWS LEFT THE GRID WIDGETS (the user's call: "▲▼ i
  // dont think those arrows are usefull anymore, since its a grid now"):
  // the four widget sections (macro/ticker/ranking/alert) position by
  // DRAGGING on the grid itself — the ▲▼ there reordered a reading
  // order nobody could see, so they are GONE. The ⭐ TABLE's column
  // rows keep theirs (a table column IS a 1-D order — the arrows still
  // mean exactly what they say there).
  function moveBtns(list, i, attr) {
    return '<button class="cart-icon-btn" data-hm-up="' + attr + i + '"' +
        (i === 0 ? ' disabled' : '') + ' title="▲ Mover para cima">▲</button>' +
      '<button class="cart-icon-btn" data-hm-down="' + attr + i + '"' +
        (i === list.length - 1 ? ' disabled' : '') +
        ' title="▼ Mover para baixo">▼</button>';
  }

  // [v2.0.6] The DRAG HANDLE — every ordered row gains a ⠿ grip next to
  // the ▲▼ arrows (the user's ask: "add an option to grab and drag to
  // organize as well, that way it wont go up just 1"). The handle is
  // the draggable element; dragover reorders the <li> live and the
  // drop commits the DOM order back into the state array (same
  // immediate-save flow as the arrows — msg('') + render() +
  // saveLayout()).
  function dragHandle() {
    return '<span class="hm-drag-handle" draggable="true" ' +
      'title="⠿ Arraste para reordenar" aria-label="Arraste para reordenar">⠿</span>';
  }

  // [v2.1.0] The SIZE SELECT — every widget row carries its bucket
  // (small/medium/large/full — the layout entry's `width`, the same
  // buckets the grid wears). Same immediate-save flow as ▲▼.
  // [v2.1.1] THE HEIGHT SELECT JOINS IT (the user's ask: "on ⚙️ Gerenciar
  // Painel there is a way to manage the size in height, but not
  // width" — both are managed now): the row units (1,0–9,0 in 0,5
  // steps — 1 linha = 92px; the family defaults ride the ⚙️ hints:
  // macro 1 · ticker 3 · ranking 4,5 · alert 2, the user's ratio sheet
  // that stacks 3 📈 beside 1 📊 and fits the 10 ranking rows in 1 🃏
  // with no dead space).
  function sizeSelect(id) {
    var cur = widthFor(id);
    var opts = '';
    // [v2.1.3] the resize grip writes NUMERIC widths (1..cols columns)
    // — the select shows the live count as its own selected option
    // ("N cols (grip)"); picking a bucket replaces it (the grip is the
    // free path, the select the quick path).
    if (typeof cur === 'number' && isFinite(cur)) {
      opts += '<option value="' + cur + '" selected>' + cur +
        (cur === 1 ? ' col' : ' cols') + ' (grip)</option>';
    }
    opts += [['small', 'S · 1 col'], ['medium', 'M · 2 cols'],
             ['large', 'L · 3 cols'], ['full', 'Full · linha']]
      .map(function(o) {
        return '<option value="' + o[0] + '"' +
          (o[0] === cur ? ' selected' : '') + '>' + o[1] + '</option>';
      }).join('');
    return '<select class="hm-size-sel" data-hm-size="' + esc(id) +
      '" title="Largura do widget no grid">' + opts + '</select>';
  }

  function heightSelect(id) {
    var cur = heightFor(id);
    var opts = [];
    // 1,0 a 9,0 in 0,5 steps — the half unit the uploaded example asked
    // for (the value rides the dot form; the label reads pt-BR).
    for (var i = 2; i <= 18; i++) {
      var h = i / 2;
      var lbl = String(h).replace('.', ',');
      opts.push('<option value="' + h + '"' +
        (h === cur ? ' selected' : '') + '>' + lbl + '</option>');
    }
    return '<select class="hm-size-sel hm-h-sel" data-hm-hsize="' + esc(id) +
      '" title="Altura do widget em linhas do grid (1 linha = 92px, ' +
      'passo de 0,5)">' + opts.join('') + '</select>';
  }

  // The two selects side by side (Largura × Altura) on every row.
  function sizeControls(id) {
    return sizeSelect(id) + heightSelect(id);
  }

  // [v2.1.5 · F4] THE RANKING "linhas" SELECT — how many rows the 🃏
  // card SHOWS (opts.rows on the layout entry, 5 or 10; the default
  // selection is 10 — a card with no opts yet shows everything the
  // server ships, and the first pick writes the opts). A pasted/custom
  // value outside 5/10 rides as its own option, the grip's own
  // "(grip)" precedent from sizeSelect.
  function rowsSelect(id) {
    var cur = 0;
    for (var i = 0; i < st.layout.length; i++) {
      var le = st.layout[i];
      if (le && le.id === id && le.opts) {
        var r = parseFloat(le.opts.rows);
        if (isFinite(r) && r >= 1 && r <= 20) cur = Math.round(r);
      }
    }
    if (!cur) cur = 10;
    var opts = '';
    if (cur !== 5 && cur !== 10) {
      opts += '<option value="' + cur + '" selected>' + cur +
        ' linhas (custom)</option>';
    }
    opts += [5, 10].map(function(n) {
      return '<option value="' + n + '"' + (n === cur ? ' selected' : '') +
        '>' + n + ' linhas</option>';
    }).join('');
    return '<select class="hm-size-sel hm-rows-sel" data-hm-rows="' + esc(id) +
      '" title="Linhas que o card de ranking mostra">' + opts + '</select>';
  }

  function render() {
    var body = document.getElementById('home-manage-body');
    if (!body) return;
    // [v2.1.1] NO DERIVATION HERE — the v2.1.0 bug: render() re-derived
    // the lists from st.layout on EVERY render, reverting the ▲▼🗑️+
    // mutations before the save read them (deriveLists runs once per
    // load now — see loadState). render() only paints.
    // A failed settings load must NOT render empty lists — the next
    // mutation would save them and wipe the user's layout.
    if (st.loadError) {
      body.innerHTML = '<p class="cart-muted">⚠️ Não foi possível carregar ' +
        'as configurações — feche e abra de novo.</p>';
      return;
    }
    var h = '';

    // [v2.1.5 · F3] THE LAYOUT TOOLBAR — the box's own TOP ROW: four
    // layout-level actions the per-widget rows can't express — reset
    // to the seed (PUT painel.layout [] — the server re-seeds from the
    // legacy lists), ONE-LEVEL undo (window.__pnlPushUndo's stack —
    // every layout save in this file feeds it), and copy/paste the
    // layout JSON (backup + restore, across browsers too). The clicks
    // live in the delegated handler below (data-hm-tool).
    h += '<div class="hm-toolbar">' +
      '<button type="button" class="cart-btn hm-tool-btn" data-hm-tool="reset" ' +
        'title="Descarta o layout salvo e volta ao padrão (as posições atuais do grid são perdidas)">♻️ Restaurar padrão</button>' +
      '<button type="button" class="cart-btn hm-tool-btn" data-hm-tool="undo" ' +
        'title="Volta o layout que estava salvo antes da última alteração (arrasto, redimensionamento, ✕ ou ⚙️)">↩️ Desfazer a última alteração</button>' +
      '<button type="button" class="cart-btn hm-tool-btn" data-hm-tool="copy" ' +
        'title="Copia o layout atual como JSON (backup ou para colar em outro navegador)">📋 Copiar layout</button>' +
      '<button type="button" class="cart-btn hm-tool-btn" data-hm-tool="paste" ' +
        'title="Aplica um layout colado (JSON) no lugar do atual">📥 Colar layout</button>' +
      '</div>';

    // 📈 KPIs macro — [v1.28.3] the FIRST set: which macro cards
    // show and in what order; the hidden catalog options below (+ to
    // add — the Mercado families' new KPIs live there).
    // [v2.1.0] the section is the GRID's macro slice (the flat
    // layout's order); the size select rides every row.
    var hiddenKpis = st.kpiCatalog
      .map(function(c) { return c.key; })
      .filter(function(k) { return st.kpiKeys.indexOf(k) < 0; });
    h += '<section class="cart-manage-sec" data-hm-sec="macro"><h4>📈 KPIs macro</h4>' +
      '<p class="cart-muted">💡 Os KPIs do Painel — a ORDEM aqui é a de ' +
      'leitura (a pilha do celular e o empilhamento de reserva); no ' +
      'desktop a POSIÇÃO é a do grid: arraste o card no próprio Painel ' +
      '(as opções novas vêm das famílias do Mercado: CDI e Meta Selic ' +
      '(Juros), INPC (Inflação) e Poupança). Largura e altura do grid: ' +
      'S/M/L/Full colunas × 1,0–9,0 linhas em passos de 0,5 (o padrão ' +
      'macro é 1 linha — 3 📈 empilham ao lado de 1 📊 ticker; o padrão ' +
      'do 🃏 ranking é 4,5 — 1,5 📊 — os 10 itens cabem sem sobra). ' +
      'Adicionar/ocultar aqui NUNCA mexe nas posições do grid.</p>';
    h += st.kpiKeys.length
      ? '<ul class="cart-manage-list" data-hm-list="macro">' + st.kpiKeys.map(function(k, i) {
          return '<li data-hm-key="' + esc(k) + '">' + dragHandle() +
            '<label class="hm-card-label">' +
            '<input type="checkbox" checked data-hm-macro="' + esc(k) + '">' +
            '<span class="cart-mname">' + esc(kpiTitle(k)) + '</span></label>' +
            '<span class="cart-actions">' + sizeControls('macro:' + k) +
            '<button class="cart-icon-btn" data-hm-del-m="' + i +
            '" title="🗑️ Ocultar KPI">🗑️</button></span></li>';
        }).join('') + '</ul>'
      : '<p class="cart-muted">Nenhum KPI — o Painel abre direto nos cards ' +
        'de tickers.</p>';
    if (hiddenKpis.length) {
      h += '<div class="hm-hidden-row"><span class="hm-hidden-title">Ocultos:</span>' +
        hiddenKpis.map(function(k) {
          return '<button class="cart-btn hm-enable" data-hm-showm="' + esc(k) +
            '" title="Mostrar no Painel">+ ' + esc(kpiTitle(k)) + '</button>';
        }).join('') + '</div>';
    }
    h += '</section>';

    // 📊 KPIs de tickers
    h += '<section class="cart-manage-sec" data-hm-sec="kpis"><h4>📊 KPIs de tickers</h4>' +
      '<p class="cart-muted">💡 Cards de cotação (tamanho médio, na própria ' +
      'faixa entre os KPIs macro e os rankings) — ações, FIIs, ETFs e ' +
      'BDRs (ex.: PETR4, HGBS11, BOVA11, AAPL34).</p>' +
      '<div class="cart-watch-add">' +
      '<input type="text" id="hm-kpi-input" maxlength="8" placeholder="PETR4" ' +
      'style="text-transform: uppercase;" aria-label="Ticker do KPI">' +
      '<button class="cart-btn" id="hm-kpi-add">➕ Adicionar</button></div>';
    h += st.kpis.length
      ? '<ul class="cart-manage-list" data-hm-list="kpis">' + st.kpis.map(function(tk, i) {
          return '<li data-hm-key="' + esc(tk) + '">' + dragHandle() +
            '<span class="cart-mname cart-tk">' + esc(tk) + '</span>' +
            '<span class="cart-actions">' + sizeControls('ticker:' + tk) +
            '<button class="cart-icon-btn" data-hm-del-k="' + i +
            '" title="🗑️ Remover KPI">🗑️</button></span></li>';
        }).join('') + '</ul>'
      : '<p class="cart-muted">💡 Nenhum KPI — adicione um ticker acima.</p>';
    h += '</section>';

    // 🃏 Cards de ranking — the visible ones (order + uncheck) then the
    // hidden ones (a + re-enables, at the end of the row).
    var hidden = st.catalog
      .map(function(c) { return c.key; })
      .filter(function(k) { return st.cards.indexOf(k) < 0; });
    h += '<section class="cart-manage-sec" data-hm-sec="cards"><h4>🃏 Cards de ranking</h4>' +
      '<p class="cart-muted">💡 Marque as caixas que aparecem no Painel ' +
      'e ordene com ⠿ (a ordem de leitura) — a posição no grid é a do ' +
      'próprio Painel (arraste o card). Cada mudança salva na hora.</p>';
    h += st.cards.length
      ? '<ul class="cart-manage-list" data-hm-list="cards">' + st.cards.map(function(k, i) {
          return '<li data-hm-key="' + esc(k) + '">' + dragHandle() +
            '<label class="hm-card-label">' +
            '<input type="checkbox" checked data-hm-card="' + esc(k) + '">' +
            '<span class="cart-mname">' + esc(title(k)) + '</span></label>' +
            '<span class="cart-actions">' + sizeControls('ranking:' + k) +
            // [v2.1.5 · F4] the "linhas" select — a ranking-only
            // control (how many rows the card shows).
            rowsSelect('ranking:' + k) +
            '<button class="cart-icon-btn" data-hm-del-c="' + i +
            '" title="🗑️ Ocultar card">🗑️</button></span></li>';
        }).join('') + '</ul>'
      : '<p class="cart-muted">Nenhuma caixa visível — o Painel mostra só ' +
        'os KPIs de tickers.</p>';
    if (hidden.length) {
      h += '<div class="hm-hidden-row"><span class="hm-hidden-title">Ocultas:</span>' +
        hidden.map(function(k) {
          return '<button class="cart-btn hm-enable" data-hm-show="' + esc(k) +
            '" title="Mostrar no Painel">+ ' + esc(title(k)) + '</button>';
        }).join('') + '</div>';
    }
    h += '</section>';

    // [v2.1.0] ⚠️ Avisos — the grid's fourth family. The catalog rides
    // the home payload (alert_catalog).
    // [v2.1.8] STALE IDS NEVER SHOW (and never ride a re-save): a
    // retired alert widget can still live in a SAVED painel.layout —
    // the server drops it at resolve; the ⚙️ box prunes it here too
    // (no phantom rows, and the next save writes the clean list).
    // [v2.1.9] the PROVENTOS pair is back (offline + shared — see the
    // home.py catalog note); the demonstrações pair retired THIS time
    // (the user's correction — that pair was the 30s one).
    if (st.alertCatalog.length) {
      var _knownAlerts = {};
      st.alertCatalog.forEach(function(c) { _knownAlerts[c.key] = true; });
      st.alerts = st.alerts.filter(function(k) {
        return _knownAlerts[k];
      });
    }
    var alertTitle = function(k) {
      for (var i = 0; i < st.alertCatalog.length; i++) {
        if (st.alertCatalog[i].key === k) return st.alertCatalog[i].title;
      }
      return k;
    };
    var hiddenAlerts = st.alertCatalog
      .map(function(c) { return c.key; })
      .filter(function(k) { return st.alerts.indexOf(k) < 0; });
    h += '<section class="cart-manage-sec" data-hm-sec="alerts"><h4>⚠️ Avisos</h4>' +
      '<p class="cart-muted">💡 Os cards de proventos do Painel — 📅 ' +
      'Próximos (os DPA anunciados a caminho) e 💰 Últimos (os créditos ' +
      'dos últimos 30 dias), cada um nas abas Minha carteira ↔ Todos. ' +
      'Leitura local (sem sincronizar pela rede) — sincronize os ' +
      'proventos na página Sincronização. Arraste no grid para onde ' +
      'fizer sentido.</p>';
    h += st.alerts.length
      ? '<ul class="cart-manage-list" data-hm-list="alerts">' + st.alerts.map(function(k, i) {
          return '<li data-hm-key="' + esc(k) + '">' + dragHandle() +
            '<label class="hm-card-label">' +
            '<input type="checkbox" checked data-hm-alert="' + esc(k) + '">' +
            '<span class="cart-mname">' + esc(alertTitle(k)) + '</span></label>' +
            '<span class="cart-actions">' + sizeControls('alert:' + k) +
            '<button class="cart-icon-btn" data-hm-del-a="' + i +
            '" title="🗑️ Ocultar aviso">🗑️</button></span></li>';
        }).join('') + '</ul>'
      : '<p class="cart-muted">Nenhum aviso visível.</p>';
    if (hiddenAlerts.length) {
      h += '<div class="hm-hidden-row"><span class="hm-hidden-title">Ocultos:</span>' +
        hiddenAlerts.map(function(k) {
          return '<button class="cart-btn hm-enable" data-hm-showa="' + esc(k) +
            '" title="Mostrar no Painel">+ ' + esc(alertTitle(k)) + '</button>';
        }).join('') + '</div>';
    }
    h += '</section>';

    // ⭐ Tickers Observados — the watchlist, IN the Painel
    // [v2.0.18] …and its COLUMN MANAGER (the user's ask: "also make
    // ⚙️ Gerenciar ⭐ management of only this box, to add, remove and
    // organize the columns") — which columns the table shows and in
    // what order (home.watch_columns; the same manage flow as the
    // three card sets: ☑ + ▲▼ + ⠿ drag, immediate save).
    h += '<section class="cart-manage-sec" data-hm-sec="watch"><h4>⭐ Tickers Observados</h4>' +
      '<p class="cart-muted">💡 Os tickers acompanhados no Painel — com ' +
      'cotação, variação do dia e máx/mín de 52 semanas.</p>' +
      '<div class="cart-watch-add">' +
      '<input type="text" id="hm-watch-input" maxlength="8" placeholder="PETR4" ' +
      'style="text-transform: uppercase;" aria-label="Ticker observado">' +
      '<button class="cart-btn" id="hm-watch-add">➕ Adicionar</button></div>';
    h += st.watch.length
      ? '<ul class="cart-manage-list">' + st.watch.map(function(tk) {
          return '<li><span class="cart-mname cart-tk">' + esc(tk) + '</span>' +
            '<span class="cart-actions">' +
            '<button class="cart-icon-btn" data-hm-del-w="' + esc(tk) +
            '" title="🗑️ Remover dos observados">🗑️</button></span></li>';
        }).join('') + '</ul>'
      : '<p class="cart-muted">💡 Nenhum ticker observado — adicione acima ' +
        'ou pela ⭐ na página da empresa.</p>';
    var colsAll = Object.keys(WATCH_COLUMNS);
    var hiddenCols = colsAll.filter(function(c) {
      return st.watchCols.indexOf(c) < 0;
    });
    h += '<div class="hm-cols-block"><h5 class="hm-cols-title">🧱 Colunas da tabela</h5>' +
      '<p class="cart-muted">💡 Quais colunas a tabela ⭐ mostra e em que ordem ' +
      '— desmarque para ocultar, ordene com ▲▼ ou arrastando pelo ⠿.</p>';
    h += st.watchCols.length
      ? '<ul class="cart-manage-list" data-hm-list="watchcols">' +
          st.watchCols.map(function(c, i) {
            return '<li data-hm-key="' + esc(c) + '">' + dragHandle() +
              '<label class="hm-card-label">' +
              '<input type="checkbox" checked data-hm-col="' + esc(c) + '">' +
              '<span class="cart-mname">' + esc(WATCH_COLUMNS[c].title) +
              '</span></label>' +
              '<span class="cart-actions">' + moveBtns(st.watchCols, i, 'w') +
              '<button class="cart-icon-btn" data-hm-del-wcol="' + i +
              '" title="🗑️ Ocultar coluna">🗑️</button></span></li>';
          }).join('') + '</ul>'
      : '<p class="cart-muted">Nenhuma coluna marcada — o Painel usa o ' +
        'catálogo padrão.</p>';
    if (hiddenCols.length) {
      h += '<div class="hm-hidden-row"><span class="hm-hidden-title">Ocultas:</span>' +
        hiddenCols.map(function(c) {
          return '<button class="cart-btn hm-enable" data-hm-showcol="' + esc(c) +
            '" title="Mostrar na tabela">+ ' + esc(WATCH_COLUMNS[c].title) + '</button>';
        }).join('') + '</div>';
    }
    h += '</div></section>';

    body.innerHTML = h;
  }

  // ── state loaders ─────────────────────────────────────────────────────
  function loadState(cb) {
    var jobs = 3;
    st.loadError = false;
    function done() {
      if (--jobs === 0) {
        st.loaded = true;
        // [v2.1.1] the four section views derive from the flat layout
        // ONCE PER LOAD (the v2.1.0 render()-derives bug — every ▲▼🗑️+
        // mutation was reverted before the save read it).
        deriveLists();
        // [v2.1.5 · F3] the UNDO stack's pre-change truth: what the
        // server agreed to at load (the ⚙️ mutations write st.layout
        // BEFORE putLayout saves, so st.layout itself is already the
        // NEW arrangement by then — see putLayout's own push).
        st._lastSaved = cloneLayout(st.layout);
        if (cb) cb();
      }
    }
    fetch('/api/webui/settings?_t=' + Date.now())
      .then(function(r) { return r.json(); })
      .then(function(j) {
        var vals = {};
        (j && j.sections || []).forEach(function(s) {
          (s.settings || []).forEach(function(x) { vals[x.key] = x.value; });
        });
        // [v2.1.0] THE GRID — the saved flat layout is the widget truth;
        // the three legacy lists are the SEED fallback (the server
        // resolves them when painel.layout is unset — the resolved
        // layout rides the home payload below).
        // [v2.1.3 · openai 8] A hand-edited settings file can carry a
        // NON-ARRAY in any of these keys (the old code crashed on
        // "home.kpis": "PETR4" — .map is not a function and the whole
        // box died): every list read goes through the array guard and
        // degrades to [] instead.
        function _arr(v) {
          return Array.isArray(v) ? v : [];
        }
        st.savedLayout = Array.isArray(vals['painel.layout'])
          ? vals['painel.layout'] : [];
        st.kpiKeys = _arr(vals['home.kpis']).map(String);
        st.kpis = _arr(vals['home.ticker_kpis']).map(String);
        st.cards = _arr(vals['home.cards']).map(String);
        st.layout = (st.savedLayout && st.savedLayout.length)
          ? st.savedLayout : [];
        // [v2.0.18] the ⭐ table's column order (home.watch_columns)
        st.watchCols = _arr(vals['home.watch_columns']).map(String)
          .filter(function(c) { return WATCH_COLUMNS[c]; });
        if (!st.watchCols.length) st.watchCols = Object.keys(WATCH_COLUMNS);
        done();
      })
      .catch(function() { st.loadError = true; done(); });
    // [v1.28.3] BOTH catalogs (cards + macro KPIs) ride the same
    // home payload — warm from the pane's own load, one fetch cold.
    // [v2.1.0] …and so do the ALERT catalog + the RESOLVED layout
    // (the server's seed when nothing is saved).
    // [v2.1.13.1] THE STALL FIX: the cold path no longer fetches the
    // FULL /api/webui/home (a stuck home build — the round's
    // b3-dividends self-heal — hung the ⚙️ box itself at "Carregando
    // configurações…", the ONE screen that could disable the offending
    // card). The catalogs + the resolved layout come from the
    // LIGHTWEIGHT /api/webui/home/layout (settings reads only), and
    // the fetch carries a 12s abort so even a dead server opens the
    // box with the honest retry instead of hanging forever.
    var cat = (window._homeData && window._homeData.card_catalog) || null;
    var kcat = (window._homeData && window._homeData.kpi_catalog) || null;
    var acat = (window._homeData && window._homeData.alert_catalog) || null;
    var rlayout = (window._homeData && window._homeData.layout) || null;
    if (cat && cat.length) {
      st.catalog = cat;
      st.kpiCatalog = kcat && kcat.length ? kcat : [];
      st.alertCatalog = acat || [];
      if (!st.layout.length && rlayout && rlayout.length) st.layout = rlayout;
      done();
    } else {
      var _hmCtl = (typeof AbortController !== 'undefined')
        ? new AbortController() : null;
      var _hmTmr = _hmCtl
        ? setTimeout(function() { _hmCtl.abort(); }, 12000) : null;
      fetch('/api/webui/home/layout?_t=' + Date.now(),
            _hmCtl ? { signal: _hmCtl.signal } : {})
        .then(function(r) { return r.json(); })
        .then(function(d) {
          if (_hmTmr) clearTimeout(_hmTmr);
          st.catalog = d.card_catalog || [];
          st.kpiCatalog = d.kpi_catalog || [];
          st.alertCatalog = d.alert_catalog || [];
          if (!st.layout.length && d.layout && d.layout.length) {
            st.layout = d.layout;
          }
          done();
        })
        .catch(function() {
          if (_hmTmr) clearTimeout(_hmTmr);
          st.catalog = []; st.kpiCatalog = [];
          st.alertCatalog = []; st.layout = [];
          st.loadError = true;
          done();
        });
    }
    fetch('/api/webui/portfolio/state?_t=' + Date.now())
      .then(function(r) { return r.json(); })
      .then(function(s) {
        st.watch = (s.watchlist || []).map(function(w) { return w.ticker; });
        done();
      })
      .catch(function() { st.watch = []; done(); });
  }

  function reloadWatch(cb) {
    fetch('/api/webui/portfolio/state?_t=' + Date.now())
      .then(function(r) { return r.json(); })
      .then(function(s) {
        st.watch = (s.watchlist || []).map(function(w) { return w.ticker; });
        if (cb) cb();
      })
      .catch(function() { if (cb) cb(); });
  }

  function addTicker(list, value) {
    var v = (value || '').trim().toUpperCase();
    if (!v) return null;
    if (!_HM_TICKER_RE.test(v)) return 'Ticker inválido — use o padrão B3 (ex: PETR4, BOVA11).';
    if (list.indexOf(v) >= 0) return v + ' já está na lista.';
    list.push(v);
    return null;
  }

  // ── one delegated listener for the whole body (re-rendered per change) ──
  var body = document.getElementById('home-manage-body');
  body.addEventListener('click', function(e) {
    var t = e.target && e.target.closest ? e.target.closest('button') : null;
    if (!t) return;
    var i, k, touched = false;
    // [v2.1.5 · F3] THE LAYOUT TOOLBAR (the box's top row) — reset ·
    // undo · copy · paste. Every branch RETURNS (they own the whole
    // click; the `touched` flow below is the per-widget rows' own).
    var tool = t.hasAttribute('data-hm-tool')
      ? t.getAttribute('data-hm-tool') : null;
    if (tool === 'reset') {
      if (!confirm('Restaurar o layout padrão? Suas posições atuais do grid serão perdidas.')) return;
      // the pre-change arrangement rides the undo stack — a reset is
      // reversible through the ↩️ button too.
      window.__pnlPushUndo(st._lastSaved || st.layout);
      fetch('/api/webui/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        // [] = unset — the server re-seeds from the legacy lists (the
        // same write putLayout makes, the minimal body for this one).
        body: JSON.stringify({ 'painel.layout': [] })
      })
        .then(function(r) { return r.json(); })
        .then(function(j) {
          if (!j || !j.ok) { msg('⚠️ Não foi possível restaurar o padrão.'); return; }
          // the modal's own state follows (the seed = the four lists
          // above, which a reset never touches): the positions/sizes
          // are gone, the visible sets stay exactly as they are.
          st.layout = [];
          st._lastSaved = [];
          render();
          msg('♻️ Layout padrão restaurado');
          refreshPainel();
        })
        .catch(function() { msg('Erro ao restaurar.'); });
      return;
    }
    if (tool === 'undo') {
      var ujson = window.__pnlPopUndo();
      if (!ujson) { msg('Nada para desfazer.'); return; }
      var ulayout = parseLayoutJson(ujson);
      if (!ulayout) {
        window.__pnlClearUndo();
        msg('⚠️ O layout guardado para desfazer é inválido.');
        return;
      }
      fetch('/api/webui/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(legacyBody(ulayout))
      })
        .then(function(r) { return r.json(); })
        .then(function(j) {
          if (!j || !j.ok) { msg('⚠️ Não foi possível desfazer.'); return; }
          // ONE-LEVEL: the slot clears only on the CONFIRMED restore (a
          // failed PUT keeps it — the user can retry); the undo itself
          // never pushes (it would eat its own slot).
          window.__pnlClearUndo();
          st.layout = ulayout;
          st._lastSaved = cloneLayout(ulayout);
          deriveLists();
          render();
          msg('↩️ Layout anterior restaurado');
          refreshPainel();
        })
        .catch(function() { msg('Erro ao desfazer.'); });
      return;
    }
    if (tool === 'copy') {
      var cjson = null;
      try { cjson = JSON.stringify(st.layout || []); } catch (err) { cjson = null; }
      if (!cjson) { msg('⚠️ Nada para copiar.'); return; }
      var copyOk = function() {
        msg('📋 Layout copiado — guarde o JSON e aplique com o 📥.');
      };
      var copyFallback = function() {
        // the permission denied / the insecure context — the manual
        // path: the JSON in a prompt, the user copies it by hand.
        prompt('Copie o JSON do layout abaixo:', cjson);
        msg('📋 Copie o JSON exibido acima para guardar o layout.');
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(cjson).then(copyOk, copyFallback);
      } else {
        copyFallback();
      }
      return;
    }
    if (tool === 'paste') {
      var applyPaste = function(text) {
        var entries = parseLayoutJson(text);
        if (!entries) {
          msg('⚠️ Nada válido para colar — esperado o JSON de uma lista de ' +
            'widgets ({id, section, row, col, width, height, opts}).');
          return;
        }
        window.__pnlPushUndo(st._lastSaved || st.layout);
        fetch('/api/webui/settings', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(legacyBody(entries))
        })
          .then(function(r) { return r.json(); })
          .then(function(j) {
            if (!j || !j.ok) { msg('⚠️ Não foi possível aplicar o layout colado.'); return; }
            // the modal walks with the pasted truth (the positions
            // change, the four lists re-derive from the new layout).
            st.layout = entries;
            st._lastSaved = cloneLayout(entries);
            deriveLists();
            render();
            msg('📥 Layout colado — ' + entries.length + ' widgets aplicados.');
            refreshPainel();
          })
          .catch(function() { msg('Erro ao aplicar o layout colado.'); });
      };
      if (navigator.clipboard && navigator.clipboard.readText) {
        navigator.clipboard.readText()
          .then(function(text) { applyPaste(text); })
          .catch(function() {
            var pt = prompt('Cole aqui o JSON do layout:');
            if (pt) applyPaste(pt);
          });
      } else {
        var pt2 = prompt('Cole aqui o JSON do layout:');
        if (pt2) applyPaste(pt2);
      }
      return;
    }
    if (t.id === 'hm-kpi-add') {
      var err = addTicker(st.kpis, (document.getElementById('hm-kpi-input') || {}).value);
      if (err) { msg(err); return; }
      touched = true;
    } else if (t.id === 'hm-watch-add') {
      var wv = ((document.getElementById('hm-watch-input') || {}).value || '').trim().toUpperCase();
      if (!wv) return;
      if (!_HM_TICKER_RE.test(wv)) { msg('Ticker inválido — use o padrão B3 (ex: PETR4, BOVA11).'); return; }
      if (st.watch.indexOf(wv) >= 0) { msg(wv + ' já está na lista.'); return; }
      fetch('/api/webui/portfolio/watchlist', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ticker: wv }),
      })
        .then(function(r) { return r.json(); })
        .then(function(j) {
          if (!j || !j.ok) {
            msg((j && j.errors && j.errors.ticker) || 'Ticker inválido.');
            return;
          }
          msg('✅ ' + wv + ' adicionado aos observados');
          reloadWatch(function() { render(); loadPortfolioWidget(true); });
        })
        .catch(function() { msg('Erro ao adicionar.'); });
      return;
    } else if (t.hasAttribute('data-hm-up') || t.hasAttribute('data-hm-down')) {
      // [v2.1.2] ONLY the ⭐ table's columns carry the arrows now (the
      // widget sections reorder by ⠿/grid-drag — attr value: 'w<idx>').
      var down = t.hasAttribute('data-hm-down');
      var attr = t.getAttribute('data-hm-up') !== null ? 'data-hm-up' : 'data-hm-down';
      var prefix = t.getAttribute(attr).charAt(0);
      var list = prefix === 'k' ? st.kpis
        : (prefix === 'm' ? st.kpiKeys
           : (prefix === 'a' ? st.alerts
              : (prefix === 'w' ? st.watchCols : st.cards)));
      var idx = parseInt(t.getAttribute(attr).slice(1), 10);
      var to = down ? idx + 1 : idx - 1;
      if (to < 0 || to >= list.length) return;
      var tmp = list[idx]; list[idx] = list[to]; list[to] = tmp;
      touched = true;
    } else if (t.hasAttribute('data-hm-del-k')) {
      i = parseInt(t.getAttribute('data-hm-del-k'), 10);
      st.kpis.splice(i, 1);
      touched = true;
    } else if (t.hasAttribute('data-hm-del-m')) {
      // [v1.28.3] hide a macro KPI (the 📈 list)
      i = parseInt(t.getAttribute('data-hm-del-m'), 10);
      st.kpiKeys.splice(i, 1);
      touched = true;
    } else if (t.hasAttribute('data-hm-showm')) {
      // [v1.28.3] re-enable a hidden macro KPI (at the end)
      k = t.getAttribute('data-hm-showm');
      if (st.kpiKeys.indexOf(k) < 0) { st.kpiKeys.push(k); touched = true; }
    } else if (t.hasAttribute('data-hm-del-c')) {
      i = parseInt(t.getAttribute('data-hm-del-c'), 10);
      st.cards.splice(i, 1);
      touched = true;
    } else if (t.hasAttribute('data-hm-show')) {
      k = t.getAttribute('data-hm-show');
      if (st.cards.indexOf(k) < 0) { st.cards.push(k); touched = true; }
    } else if (t.hasAttribute('data-hm-del-a')) {
      // [v2.1.0] hide an alert widget (the ⚠️ Avisos list)
      i = parseInt(t.getAttribute('data-hm-del-a'), 10);
      st.alerts.splice(i, 1);
      touched = true;
    } else if (t.hasAttribute('data-hm-showa')) {
      // [v2.1.0] re-enable a hidden alert widget (at the end)
      k = t.getAttribute('data-hm-showa');
      if (st.alerts.indexOf(k) < 0) { st.alerts.push(k); touched = true; }
    } else if (t.hasAttribute('data-hm-del-wcol')) {
      // [v2.0.18] hide a ⭐ table column
      i = parseInt(t.getAttribute('data-hm-del-wcol'), 10);
      st.watchCols.splice(i, 1);
      touched = true;
    } else if (t.hasAttribute('data-hm-showcol')) {
      // [v2.0.18] re-enable a hidden ⭐ table column
      k = t.getAttribute('data-hm-showcol');
      if (st.watchCols.indexOf(k) < 0) { st.watchCols.push(k); touched = true; }
    } else if (t.hasAttribute('data-hm-del-w')) {
      var wt = t.getAttribute('data-hm-del-w');
      fetch('/api/webui/portfolio/watchlist/' + encodeURIComponent(wt),
            { method: 'DELETE' })
        .then(function(r) { return r.json(); })
        .then(function(j) {
          if (!j || !j.ok) { msg((j && j._error) || 'Erro.'); return; }
          msg('✅ ' + wt + ' removido dos observados');
          reloadWatch(function() { render(); loadPortfolioWidget(true); });
        })
        .catch(function() { msg('Erro ao remover.'); });
      return;
    }
    if (touched) { msg(''); render(); saveLayout(); }
  });

  body.addEventListener('change', function(e) {
    var cb = e.target;
    if (!cb || !cb.hasAttribute) return;
    // [v2.1.0] the SIZE SELECTS (small/medium/large/full) — the bucket
    // writes into the layout entry and saves (the widths are preserved
    // by id through every other mutation too).
    // [v2.1.1] the HEIGHT SELECT (row units 1–8) shares the flow.
    if (cb.hasAttribute('data-hm-size')) {
      // [v2.1.2] openai 1.2 — A FRESH GRID initializes FIRST (the
      // height select's own contract, mirrored): the old flow looked
      // st.layout up before the rebuild, so the FIRST width change on
      // a fresh grid found nothing to write and the choice was lost
      // (putLayout's rebuild happened only afterward).
      if (!(st.layout && st.layout.length)) syncLayoutFromLists();
      var sid = cb.getAttribute('data-hm-size');
      for (var si = 0; si < st.layout.length; si++) {
        if (st.layout[si] && st.layout[si].id === sid) {
          st.layout[si].width = cb.value;
          break;
        }
      }
      msg(''); render(); putLayout();
      return;
    }
    if (cb.hasAttribute('data-hm-hsize')) {
      var hid = cb.getAttribute('data-hm-hsize');
      // [v2.1.1 · the ratio rework] the select's value is the DOT form
      // of the human-unit height (1,0–9,0 in 0,5 steps — parseFloat, not
      // parseInt: "4,5"'s own select writes "4.5"). A FRESH grid (no
      // saved layout yet) rebuilds first — the entry must exist to
      // carry the choice (the size was silently lost before).
      if (!(st.layout && st.layout.length)) syncLayoutFromLists();
      var hval = parseFloat(String(cb.value).replace(',', '.'));
      for (var hi = 0; hi < st.layout.length; hi++) {
        if (st.layout[hi] && st.layout[hi].id === hid) {
          st.layout[hi].height = (isFinite(hval) && hval >= 1 && hval <= 9)
            ? Math.round(hval * 2) / 2 : heightFor(hid);
          break;
        }
      }
      msg(''); render(); putLayout();
      return;
    }
    // [v2.1.5 · F4] THE "linhas" SELECT (ranking only) — the choice
    // writes opts.rows on the layout entry (a fresh {rows: N} over the
    // entry's other opts keys, if any) and saves through the putLayout
    // path: the PUT body is st.layout AS-IS, so the positions never
    // re-flow (exactly the width/height selects' own contract).
    if (cb.hasAttribute('data-hm-rows')) {
      var rid = cb.getAttribute('data-hm-rows');
      if (!(st.layout && st.layout.length)) syncLayoutFromLists();
      var rnum = parseInt(cb.value, 10);
      for (var ri = 0; ri < st.layout.length; ri++) {
        if (st.layout[ri] && st.layout[ri].id === rid) {
          var o = {};
          if (st.layout[ri].opts) {
            for (var ok in st.layout[ri].opts) o[ok] = st.layout[ri].opts[ok];
          }
          if (isFinite(rnum) && rnum >= 1 && rnum <= 20) o.rows = rnum;
          st.layout[ri].opts = o;
          break;
        }
      }
      msg(''); render(); putLayout();
      return;
    }
    // [v1.28.3] the macro-KPI checkboxes (📈) share the flow
    if (cb.hasAttribute('data-hm-macro')) {
      var mk = cb.getAttribute('data-hm-macro');
      if (!cb.checked) {
        var mi = st.kpiKeys.indexOf(mk);
        if (mi >= 0) st.kpiKeys.splice(mi, 1);
      } else if (st.kpiKeys.indexOf(mk) < 0) {
        st.kpiKeys.push(mk);
      }
      msg(''); render(); saveLayout();
      return;
    }
    // [v2.0.18] the ⭐ table's COLUMN checkboxes share the flow
    if (cb.hasAttribute('data-hm-col')) {
      var wck = cb.getAttribute('data-hm-col');
      if (!cb.checked) {
        var wci = st.watchCols.indexOf(wck);
        if (wci >= 0) st.watchCols.splice(wci, 1);
      } else if (st.watchCols.indexOf(wck) < 0) {
        st.watchCols.push(wck);
      }
      msg(''); render(); putLayout();
      return;
    }
    // [v2.1.0] the alert widgets' checkboxes (⚠️)
    if (cb.hasAttribute('data-hm-alert')) {
      var ak = cb.getAttribute('data-hm-alert');
      if (!cb.checked) {
        var ai = st.alerts.indexOf(ak);
        if (ai >= 0) st.alerts.splice(ai, 1);
      } else if (st.alerts.indexOf(ak) < 0) {
        st.alerts.push(ak);
      }
      msg(''); render(); saveLayout();
      return;
    }
    if (!cb.hasAttribute('data-hm-card')) return;
    var k = cb.getAttribute('data-hm-card');
    if (!cb.checked) {
      var i = st.cards.indexOf(k);
      if (i >= 0) st.cards.splice(i, 1);
    } else if (st.cards.indexOf(k) < 0) {
      st.cards.push(k);
    }
    msg(''); render(); saveLayout();
  });

  // ── [v2.0.6] THE DRAG-AND-DROP REORDER (the ⠿ handles) ────────────────
  // dragstart locks the dragged <li>; dragover reorders the live DOM
  // (insertBefore above/below the hovered row, same-list only); the
  // drop/dragend commits — the DOM order becomes the state array's
  // order and the same immediate save as the ▲▼ arrows runs. A drag
  // that ends outside the list (dragend with no drop) still commits:
  // the DOM was already reordered live, so the commit reads exactly
  // what the user saw. Delegated on the body (the list re-renders per
  // change — per-element listeners would die with every render).
  var hmDrag = null;   // { li, ul }
  function hmDragCommit() {
    if (!hmDrag) return;
    var ul = hmDrag.ul, li = hmDrag.li;
    hmDrag = null;
    li.classList.remove('hm-dragging');
    if (!ul.isConnected || !li.parentNode) return;
    var which = ul.getAttribute('data-hm-list');
    var arr = which === 'macro' ? st.kpiKeys
      : which === 'kpis' ? st.kpis
      : which === 'alerts' ? st.alerts
      : which === 'watchcols' ? st.watchCols
      : which === 'cards' ? st.cards : null;
    if (!arr) return;
    var order = [];
    Array.prototype.forEach.call(ul.querySelectorAll(':scope > li[data-hm-key]'),
      function(row) { order.push(row.getAttribute('data-hm-key')); });
    // only commit when the order actually changed (keys intact — the
    // list is re-rendered on every other mutation, so a half-state
    // can't sneak in here)
    if (order.length !== arr.length ||
        arr.some(function(k, i) { return k !== order[i]; })) return;
    arr.length = 0;
    Array.prototype.push.apply(arr, order);
    // [v2.1.1] a ⭐ COLUMN reorder is NOT a grid mutation — the layout
    // and its positions save untouched (putLayout); the grid families'
    // drags re-flow through the order (saveLayout).
    msg(''); render();
    if (which === 'watchcols') putLayout(); else saveLayout();
  }
  body.addEventListener('dragstart', function(e) {
    var handle = e.target && e.target.closest
      ? e.target.closest('.hm-drag-handle') : null;
    if (!handle) return;
    var li = handle.closest('li[data-hm-key]');
    var ul = li && li.closest('ul.cart-manage-list');
    if (!li || !ul) { e.preventDefault(); return; }
    hmDrag = { li: li, ul: ul };
    li.classList.add('hm-dragging');
    try {
      e.dataTransfer.effectAllowed = 'move';
      e.dataTransfer.setData('text/plain', li.getAttribute('data-hm-key') || '');
    } catch (err) { /* IE-era guard */ }
  });
  body.addEventListener('dragover', function(e) {
    if (!hmDrag) return;
    e.preventDefault();              // allow the drop
    var li = e.target && e.target.closest
      ? e.target.closest('li[data-hm-key]') : null;
    if (!li || li === hmDrag.li) return;
    var ul = li.closest('ul.cart-manage-list');
    if (ul !== hmDrag.ul) return;    // same list only (the keys differ per list)
    var rect = li.getBoundingClientRect();
    var after = (e.clientY - rect.top) > rect.height / 2;
    ul.insertBefore(hmDrag.li, after ? li.nextSibling : li);
  });
  body.addEventListener('drop', function(e) {
    if (!hmDrag) return;
    e.preventDefault();
    hmDragCommit();
  });
  body.addEventListener('dragend', function() { hmDragCommit(); });

  // Enter in the add inputs = the ➕ button
  body.addEventListener('keydown', function(e) {
    if (e.key !== 'Enter') return;
    if (e.target && e.target.id === 'hm-kpi-input') {
      e.preventDefault();
      var b = document.getElementById('hm-kpi-add');
      if (b) b.click();
    } else if (e.target && e.target.id === 'hm-watch-input') {
      e.preventDefault();
      var wb = document.getElementById('hm-watch-add');
      if (wb) wb.click();
    }
  });

  function open(sec) {
    if (typeof dlg.showModal !== 'function') return;
    dlg.showModal();
    msg('');
    loadState(function() {
      render();
      if (sec) {
        var el = dlg.querySelector('[data-hm-sec="' + sec + '"]');
        if (el) el.scrollIntoView({ block: 'start' });
      }
    });
  }

  btn.addEventListener('click', function() { open(); });

  // The widget's "⚙️ Gerenciar ⭐" button (rendered async by
  // loadPortfolioWidget) — delegation, the same pattern as the syslog.
  document.body.addEventListener('click', function(e) {
    var b = e.target && e.target.closest
      ? e.target.closest('[data-hm-open]') : null;
    if (!b) return;
    open(b.getAttribute('data-hm-open') || undefined);
  });

  // Fechar + the classic backdrop cancel (the carteira modal pattern)
  dlg.querySelectorAll('[data-close]').forEach(function(b) {
    b.addEventListener('click', function() { dlg.close(); });
  });
  var downOnDialog = false;
  dlg.addEventListener('mousedown', function(e) { downOnDialog = (e.target === dlg); });
  dlg.addEventListener('click', function(e) {
    if (e.target === dlg && downOnDialog) dlg.close();
  });
}

// ── [v1.21 fix 1] Company page — the ⭐ watch button (tab bar, every tab
// including Visão Geral). Toggles the ticker in/out of the Painel's
// Tickers Observados; state boots from GET /state (light, no compute). ──
function initCompanyWatch() {
  var btn = document.getElementById('company-watch-star');
  if (!btn || btn._booted) return;
  btn._booted = true;
  var ticker = (btn.getAttribute('data-ticker') || '').toUpperCase();
  if (!ticker) return;

  function paint(on) {
    btn.textContent = on ? '⭐' : '☆';
    btn.classList.toggle('is-on', on);
    btn.title = on
      ? '⭐ Remover ' + ticker + ' dos Tickers Observados'
      : '☆ Adicionar ' + ticker + ' aos Tickers Observados (Painel)';
    btn.setAttribute('aria-label', btn.title);
  }

  fetch('/api/webui/portfolio/state?_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(st) {
      if (!st || st._error) return;
      var on = (st.watchlist || []).some(function(w) {
        return (w.ticker || '').toUpperCase() === ticker;
      });
      paint(on);
      btn.addEventListener('click', function() {
        on = !on;
        paint(on);
        var call = on
          ? fetch('/api/webui/portfolio/watchlist', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ ticker: ticker }),
            })
          : fetch('/api/webui/portfolio/watchlist/' + encodeURIComponent(ticker),
              { method: 'DELETE' });
        call.then(function(r) { return r.json(); })
          .then(function(j) {
            if (!j || !j.ok) { on = !on; paint(on); }
          })
          .catch(function() { on = !on; paint(on); });
      });
    })
    .catch(function() { /* portfolio API down — the star stays inert */ });
}

// ── Auto-init after HTMX settle ──
function initApp() {
  // [v1.5] htmx.config.includeScriptTags = true is GONE — it disabled
  // HTMX's script sandbox (injected <script> tags in swapped content ran;
  // combined with the old reflected-XSS paths that was zero-click XSS).
  // The company page now bootstraps from data attributes (initCompanyPage).

  // Chart lifecycle: destroy Chart.js instances in every element HTMX is
  // about to remove (tab switches used to leak them — resize observers +
  // rAF loops kept running on detached canvases).
  // [WebUI 2.0] closeSyncStreamsIn joins the walk — the no-reload tab
  // navigation removes whole pages now, and the Sync page's SSE stream
  // must die with its element.
  document.body.addEventListener('htmx:beforeCleanupElement', function(evt) {
    destroyChartsIn(evt.target);
    closeSyncStreamsIn(evt.target);
  });

  // ── [v2.0.6] THE NAVIGATION LOCK + the top progress bar ──────────────
  // The user's report ("click on another switching tabs doesn't change
  // the tabs, just F5 fixes"): the two htmx navigation surfaces are
  // #content (the main tab bar) and #tab-content (the company tab bar);
  // htmx resolves the swap target at CLICK time, so two rapid clicks
  // meant two in-flight requests — the first to arrive swapped the
  // pane, and the LATE response then swapped into the DETACHED old node
  // (invisible) while still pushing ITS url: the url said one page, the
  // content showed another, and nothing but F5 reconciled them (the
  // network-verified reproduction: url=/webui/mercado with the
  // Ferramentas h1 on screen). LAST-CLICK-WINS now: a new navigation on
  // either surface aborts the previous one BEFORE it can land — the
  // aborted request never swaps and never pushes, so the page and the
  // url can never disagree again.
  // [v2.0.7] _navFlightXhr/navAbortFlight moved to the file top — the
  // client-side deep-nav switches (deepNavApply) abort the same flight
  // too, so a LATE fragment can never clobber a fresh subtab switch.
  var _navBar = null;
  function _navBarToggle(on) {
    if (on) {
      if (!_navBar) {
        _navBar = document.createElement('div');
        _navBar.className = 'nav-progress';
        _navBar.setAttribute('aria-hidden', 'true');
        document.body.appendChild(_navBar);
      }
    } else if (_navBar && _navBar.parentNode) {
      _navBar.parentNode.removeChild(_navBar);
      _navBar = null;
    }
  }
  document.body.addEventListener('htmx:beforeRequest', function(evt) {
    var d = evt.detail || {};
    var tgt = d.target;
    if (!tgt || !tgt.id ||
        (tgt.id !== 'content' && tgt.id !== 'tab-content')) return;
    if (_navFlightXhr && _navFlightXhr !== d.xhr) navAbortFlight();
    _navFlightXhr = d.xhr;
    _navBarToggle(true);
    // loadend covers success, abort, error and timeout alike — the bar
    // dies exactly when the flight does (the swap happens in onload).
    d.xhr.addEventListener('loadend', function() {
      if (_navFlightXhr === d.xhr) {
        _navFlightXhr = null;
        _navBarToggle(false);
      }
    });
  });

  // Failed HTMX swaps now show a message in the target (the old handler
  // only console.error'd — the identity card spun "Carregando…" forever
  // when /header 500'd).
  document.body.addEventListener('htmx:responseError', function(evt) {
    console.error('HTMX error:', evt.detail);
    var tgt = evt.detail && evt.detail.target;
    if (tgt && tgt.innerHTML !== undefined) {
      var code = evt.detail.xhr ? evt.detail.xhr.status : 0;
      tgt.innerHTML = '<div class="error">Falha ao carregar' + (code ? ' (HTTP ' + code + ')' : '') + '.</div>';
    }
  });

  // [v1.19] The Painel's bottom sync box refreshes every 30s (freshness
  // rows + fresh "Sincronizar" buttons after a click) — but hx-swap
  // replaces the whole <details>, collapsing an expanded box every cycle.
  // Remember the open state across swaps (the box starts collapsed; this
  // only preserves what the user opened).
  document.body.addEventListener('htmx:beforeSwap', function(evt) {
    var tgt = evt.target;
    if (tgt && tgt.classList && tgt.classList.contains('sync-box-slot')) {
      var box = tgt.querySelector('.sync-box');
      tgt._syncBoxOpen = !!(box && box.open);
    }
  });
  document.body.addEventListener('htmx:afterSwap', function(evt) {
    var tgt = evt.target;
    if (tgt && tgt.classList && tgt.classList.contains('sync-box-slot') &&
        tgt._syncBoxOpen) {
      var box = tgt.querySelector('.sync-box');
      if (box) box.open = true;
    }
  });

  document.body.addEventListener('htmx:afterSettle', function() {
    // [WebUI 2.0] The main tab bar re-syncs on every settle — the
    // no-reload navigation swaps #content, and the active tab + the
    // page <title> are the shell's own state now (also covers the
    // subtab settles: idempotent + cheap).
    syncMainTabs();
    // [v2.0.6] The subtab pills' tablist roles ride every settle too —
    // fresh fragments (#tab-content swaps) ship the plain <nav>, and
    // the boot pass assigns + aria-selected mirrors the ACTIVE class.
    ariaTabbars();
    // [WebUI 2.0.1] The company tab bar — same re-sync one level down
    // (the company tab links swap only #tab-content; the bar's active
    // state follows the URL hx-push-url keeps honest).
    syncCompanyTabs();
    // [v2.0.7] #tab-content's own attrs re-sync from the LANDED partial
    // root (the swap replaces only the innerHTML — see
    // syncTabContentAttrs) BEFORE initCompanyPage reads them below.
    syncTabContentAttrs();
    // Candlestick (Visão Geral tab)
    var canvas = document.getElementById('price-chart');
    if (canvas && !canvas._initialized) {
      canvas._initialized = true;
      var t = canvas.getAttribute('data-ticker');
      var r = canvas.getAttribute('data-range') || '1A';
      if (t) loadCandlestick(t, r);
    }
    // [WebUI 2.0.1] The company tab partials' subtabs — DATA-DRIVEN now
    // (each partial root's data-subtab, from the fragment endpoint's
    // ?sub= — the deep link …/valuation/fundamentos boots fundamentals;
    // the old hardcoded first-subtab calls are gone). Pane-guarded per
    // family: no partial, no call.
    bootCompanyTabs();
    // [v1.26 fix 1] Informações Periódicas — its OWN tab now (no-op
    // elsewhere: only the ipe tab carries #tab-ipe-events).
    initIpeTab();
    // [WebUI 2.0.1] The macro/mercado pages' subtabs — same data-driven
    // boot (the page root's data-subtab + mercado's data-family, from
    // the route context: /webui/mercado/indices/ibov boots ind:ibov).
    bootPageTabs();
    // [v1.19] Painel — the landing page's KPI row + ticker cards (no-op
    // everywhere else: only /webui carries the panes).
    loadHomeData();
    // [v2.0.7] Painel — the shared KPI column system (2 macro cards =
    // 1 ticker card; the ResizeObserver re-attaches to the fresh
    // #home-tickers a no-reload arrival brings).
    initHomeGridsSync();
    // [v1.28.3] Painel — the ⚙️ Gerenciar Painel box (ticker KPIs +
    // ranking cards + ⭐ observados; no-op everywhere else).
    initHomeManage();
    // [v1.27] Ferramentas — the Comparação picker + deep-linked comparison
    // (no-op elsewhere: only /webui/tools carries #tools-root).
    initToolsPage();
    // [v1.21] Painel — the carteira widget (⭐ Tickers Observados own
    // box first, then Minhas Carteiras grouped by user; no-op elsewhere
    // and hides itself when nothing is watched).
    loadPortfolioWidget();
    // [v1.21 fix 1] Company page — the ⭐ watch button in the tab bar
    // (no-op everywhere else: only company pages carry the button).
    initCompanyWatch();
    // Sync page (full page load or HTMX navigation)
    initSyncPage();
    // [v1.20] drawer + settings (idempotent — the _booted guards no-op
    // on every HTMX settle after the first).
    initSyslogDrawer();
    initSettingsPage();
    // [v1.21] Carteira page (idempotent — the _booted guard no-ops
    // everywhere but /webui/carteira).
    initCarteiraPage();
    // [WebUI 2.0.1] The company page's initial fragment — after a
    // no-reload main-tab swap the #tab-content element is NEW (fresh
    // placeholder + data attrs), so the boot must re-run (the _booted
    // guard rides the element, not the process).
    initCompanyPage();
  });

  initPriceRangeBar();
  initSyncButtons();
  initFinPeriodPills();
  initValTableSort();
  initCompanyPage();
  initSyncPage();
  // [WebUI 2.0] The main tab bar (active-state sync + Alt+1..9 + /
  // shortcuts) — boots ONCE per process (the shell never re-renders;
  // the guards make every later call a no-op).
  initMainTabs();
  // [v1.20] System log drawer (base.html — every page) + the
  // schema-driven settings form (settings.html — the loader no-ops
  // everywhere else).
  initSyslogDrawer();
  initSettingsPage();
  // [v1.21] Carteira — direct full-page load (the /webui/carteira page
  // is server-rendered; the loader no-ops on every other page) + the
  // Painel's carteira widget + the company page's ⭐ watch button.
  initCarteiraPage();
  loadPortfolioWidget();
  initCompanyWatch();
  // [WebUI 2.0.1] The company/macro/mercado subtab boots — DATA-DRIVEN
  // now (the partial/page roots' data-subtab attrs, so the deep links
  // /webui/company/T/valuation/fundamentos and /webui/mercado/indices/
  // ibov boot their OWN panes). These replace the old direct-load calls
  // (loadMacroSubtab('overview') + loadFocusSubtab('overview') + the
  // per-family firsts the afterSettle handler used to hardcode).
  bootCompanyTabs();
  initIpeTab();
  bootPageTabs();
  // [v1.19] Painel — direct full-page load (the /webui landing is
  // server-rendered; the loader no-ops on every other page).
  loadHomeData();
  // [v1.28.3] Painel — the ⚙️ manage box (direct full-page load; the
  // _booted guard no-ops on every other page).
  initHomeManage();
  // [v1.27] Ferramentas — direct full-page load (the /webui/tools page
  // is server-rendered; the boot guard no-ops on every other page).
  initToolsPage();
  // [WebUI 2.0.1] The tools' URL router — back/forward between
  // /webui/tools[/{tool}] switches the family (registered ONCE per
  // process; the popstate handler is window-level).
  if (!window._toolsPopBooted) {
    window._toolsPopBooted = true;
    window.addEventListener('popstate', toolsPop);
    toolsPop();
  }
  // [WebUI 2.0.2] The deep-nav interceptor — the subtab/family pills'
  // client-side switch + the back/forward re-apply (registered ONCE per
  // process; the click + popstate listeners are window-level).
  initDeepNav();

  // [v2.0.6] The hover-prefetch is GONE (see the retired-prefetch note
  // at prefetchSubtab's old home) — panes load on click. The
  // [v2.0.6] tablist keyboard pass + the pane-loading ticker join the
  // once-per-process boots here (both idempotent, both body-level).
  initTabLists();
  initPaneTicker();
  // [v2.0.7] The a11y remaining half — the search dropdown's keyboard
  // nav + the chart canvases' aria labels (both once-per-process: the
  // observer + the delegated keys live on the shell).
  initSearchKeyboard();
  initChartA11y();

  // Full page load with the chart already in the DOM (no HTMX settle).
  var canvas = document.getElementById('price-chart');
  if (canvas && !canvas._initialized) {
    canvas._initialized = true;
    var t = canvas.getAttribute('data-ticker');
    var r = canvas.getAttribute('data-range') || '1A';
    if (t) loadCandlestick(t, r);
  }
}

if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', initApp); } else { initApp(); }
