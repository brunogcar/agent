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
      // [v2.2.0.11] THE ALSO LIST — a pill may stay active for MORE
      // than its own sub (the macro's "Expectativas Focus" main pill
      // owns the whole focus* family: data-nav-also="focus_selic,
      // focus_cambio,focus" keeps it lit while any inner sub rides).
      if (!on) {
        var also = (a.getAttribute('data-nav-also') || '').split(',');
        for (var i = 0; i < also.length; i++) {
          if (also[i] === want) { on = true; break; }
        }
      }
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
  // [v2.2.1.5] THE SWITCH (the user's ask — "Início vs Fim: make a
  // switch from anual to trimestral as well"): the card re-renders
  // client-side between the annual years and the standalone quarters
  // (both payloads ride the same response — no refetch).
  if (ar && ar.length > 0) {
    var hasQr = (data.quarterly_returns || []).length > 0;
    html += '<div class="chart-section"><div class="chart-header"><div class="reg-title">Início vs Fim</div>' +
      (hasQr ? '<div class="prov-pills">' +
        '<button type="button" class="prov-pill is-active" data-iniciofim="anual">Anual</button>' +
        '<button type="button" class="prov-pill" data-iniciofim="trimestral">Trimestral</button>' +
        '</div>' : '') +
      '</div><div class="chart-container"><canvas id="inicio-fim-chart"></canvas></div>' +
      '<div class="muted fin-wf-note">Início = o primeiro fechamento do período · Fim = o último — a linha entre eles é a oscilação dentro de cada ' +
      (hasQr ? 'ano (Anual) ou trimestre (Trimestral)' : 'ano') + '.</div></div>';
  }
  tab.innerHTML = html;
  if (hist && hist.bins) renderHistogram(hist, snap.current);
  if (ar && ar.length > 0) {
    renderInicioFim(ar);
    // the switch — flips the card's chart between the annual years and
    // the quarterly labels (client-side, both series already loaded).
    if ((data.quarterly_returns || []).length > 0) {
      tab.querySelectorAll('[data-iniciofim]').forEach(function(b) {
        b.addEventListener('click', function() {
          var m = b.getAttribute('data-iniciofim');
          if (!m || tab._inicioFimMode === m) return;
          tab._inicioFimMode = m;
          tab.querySelectorAll('[data-iniciofim]').forEach(function(p) {
            p.classList.toggle('is-active', p === b);
          });
          renderInicioFim(m === 'trimestral'
            ? (data.quarterly_returns || [])
            : ar, m);
        });
      });
    }
  }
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

function renderInicioFim(ar, mode) {
  var canvas = document.getElementById('inicio-fim-chart'); if (!canvas) return; var th = chartTheme();
  if (canvas._chart) canvas._chart.destroy();
  // [v2.2.1.5] the quarterly mode labels read the row's own label
  // ("1T2025") — the annual mode keeps the year.
  var labels = ar.map(function(a) {
    return mode === 'trimestral' ? String(a.label || a.quarter || '') : String(a.year);
  });
  canvas._chart = new Chart(canvas.getContext('2d'), {
    type: 'line',
    data: { labels: labels, datasets: [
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
  // [v2.2.1.5] the line-swatch vocabulary the COMPRA/VENDA tables share
  // with the evolution charts' own line styles (dot/dash pairs — the
  // same arrays mountFibEvolutionCharts passes to borderDash).
  var dot = [2, 3], dash = [7, 4];

  function fibSwatch(color, style) {
    return '<span class="fib-swatch" style="border-top-color:' + color +
      ';border-top-style:' + (style === dot ? 'dotted' : 'dashed') +
      '" aria-hidden="true"></span>';
  }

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
    // [v2.2.1.5] THE LINE-COLORED ROWS (the user's ask: "use same
    // colors as the lines in the charts below"): each label carries a
    // small line swatch in its chart line's OWN color + dash style —
    // Entrada 1/2 yellow (dotted/dashed), Saída 1/2 blue (dotted/
    // dashed), STOP purple (dotted) — the table and the chart under it
    // read as the same series.
    html += '<tr><td>' + fibSwatch('#f5c211', dot) + 'Entrada 1 (' + e1.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(compraE1) + '</td><td class="pct">' + fmtPctColored(current ? (compraE1 - current) / current : null) + '</td></tr>';
    html += '<tr><td>' + fibSwatch('#f5c211', dash) + 'Entrada 2 (' + e2.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(compraE2) + '</td><td class="pct">' + fmtPctColored(current ? (compraE2 - current) / current : null) + '</td></tr>';
    html += '<tr><td>' + fibSwatch('#3b82f6', dot) + 'Sa\u00edda 1 (' + e1.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(compraS1) + '</td><td class="pct">' + fmtPctColored(current ? (compraS1 - current) / current : null) + '</td></tr>';
    html += '<tr><td>' + fibSwatch('#3b82f6', dash) + 'Sa\u00edda 2 (' + e2.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(compraS2) + '</td><td class="pct">' + fmtPctColored(current ? (compraS2 - current) / current : null) + '</td></tr>';
    html += '<tr><td>' + fibSwatch('#a855f7', dot) + 'STOP (' + (stopBuf * 100).toFixed(0) + '%)</td><td class="val">' + fmtBRL(compraStop) + '</td><td class="pct">' + fmtPctColored(current ? (compraStop - current) / current : null) + '</td></tr>';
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
    // [v2.2.1.5] the same line-colored swatches as the COMPRA table —
    // each row pairs with its own evolution chart's line right below.
    html += '<tr><td>' + fibSwatch('#f5c211', dot) + 'Entrada 1 (' + e1.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(vendaE1) + '</td><td class="pct">' + fmtPctColored(current ? (vendaE1 - current) / current : null) + '</td></tr>';
    html += '<tr><td>' + fibSwatch('#f5c211', dash) + 'Entrada 2 (' + e2.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(vendaE2) + '</td><td class="pct">' + fmtPctColored(current ? (vendaE2 - current) / current : null) + '</td></tr>';
    html += '<tr><td>' + fibSwatch('#3b82f6', dot) + 'Sa\u00edda 1 (' + e1.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(vendaS1) + '</td><td class="pct">' + fmtPctColored(current ? (vendaS1 - current) / current : null) + '</td></tr>';
    html += '<tr><td>' + fibSwatch('#3b82f6', dash) + 'Sa\u00edda 2 (' + e2.toFixed(3).replace('.', ',') + ')</td><td class="val">' + fmtBRL(vendaS2) + '</td><td class="pct">' + fmtPctColored(current ? (vendaS2 - current) / current : null) + '</td></tr>';
    html += '<tr><td>' + fibSwatch('#a855f7', dot) + 'STOP (' + (stopBuf * 100).toFixed(0) + '%)</td><td class="val">' + fmtBRL(vendaStop) + '</td><td class="pct">' + fmtPctColored(current ? (vendaStop - current) / current : null) + '</td></tr>';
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
// [v2.2.1.9] THE BUILDING PATTERN (the user's report: "AXIA3 still
// taking long to load, almost always fails on first try"): the
// server's COLD-MISS KICK answers an immediate {building: true} on the
// first-ever visit (the minutes-long synchronous build used to drop
// the connection — the retry then hit the just-landed row, the exact
// reported pattern). The three financeiro loaders ride ONE shared
// fetch helper: a building answer paints the honest "calculando…"
// pane and polls every 3s (short requests, no connection to drop);
// the landed row renders through the pane's own renderer; the
// bg-build failure (the server surfaces it as _error) and the
// poll-budget timeout (~12 min) both end with a RETRY button.
var _finBuildTimers = {};
var _finBuildPolls = {};
// [v2.2.1.10] THE RETRY FLAG — the pane's RETRY button answers a
// fresh bg-build failure, and the server answers _error to every
// poller for a short grace window (the consume-on-read fix — a
// second pane must see the SAME error). The retry rides ?retry=1 so
// the server re-kicks immediately instead of waiting the window out.
var _finForceRetry = {};
// [v2.2.1.10] THE LOAD CLOCK (the user's ask: "doesnt show time of
// loading anymore, not hard [now] to say how long it takes"): the
// FIRST fetch of a (ticker, view) stamps t0; the landed payload
// carries _load_ms and the pane paints the ⏱ stamp beside the ⚡
// cache note. The building pane's own elapsed line updates every
// poll (3s).
var _finBuildT0 = {};
function finLoadStamp(data) {
  var ms = data && data._load_ms;
  if (!ms || !isFinite(ms) || ms < 0) return '';
  var s = ms / 1000;
  var txt = s >= 60
    ? Math.floor(s / 60) + ' min ' + (s % 60).toFixed(0) + ' s'
    : (Math.round(s * 10) / 10).toFixed(1).replace('.', ',') + ' s';
  return '<div class="fin-load-stamp muted">⏱ carregado em ' + txt +
    '</div>';
}
function finElapsedTxt(key) {
  var t0 = _finBuildT0[key];
  if (!t0) return '0 s';
  var s = Math.max(0, Math.round((Date.now() - t0) / 1000));
  if (s < 60) return s + ' s';
  return Math.floor(s / 60) + ' min ' + (s % 60) + ' s';
}
function finFetchOverview(ticker, view, tab, onReady) {
  var key = ticker + ':' + view;
  if (!_finBuildT0[key]) _finBuildT0[key] = Date.now();
  var retry = _finForceRetry[key] ? 1 : 0;
  _finForceRetry[key] = false;
  fetch('/api/webui/company/' + encodeURIComponent(ticker) +
        '/financials-overview?view=' + encodeURIComponent(view) +
        (retry ? '&retry=1' : '') + '&_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(data) {
      if (data && data._error) {
        finBuildEnd(tab, ticker, view,
          '<div class="error">Erro: ' + esc(data._error) + '</div>');
        return;
      }
      if (data && data.building) {
        finBuildPoll(tab, ticker, view, onReady);
        return;
      }
      _finBuildPolls[ticker + ':' + view] = 0;
      // [v2.2.1.10] the boot-to-painted clock — the WHOLE cold walk
      // (the first fetch + every 3s poll) rides the payload so the
      // pane can say how long the load took.
      if (_finBuildT0[key]) {
        data._load_ms = Date.now() - _finBuildT0[key];
        delete _finBuildT0[key];
      }
      onReady(data);
    })
    .catch(function(err) {
      finBuildEnd(tab, ticker, view,
        '<div class="error">Erro: ' + esc(err.message) + '</div>');
    });
}
function finBuildEnd(tab, ticker, view, html) {
  _finBuildPolls[ticker + ':' + view] = 0;
  delete _finBuildT0[ticker + ':' + view];
  tab.innerHTML = html +
    '<button type="button" class="settings-btn sp-retry-btn" ' +
    'data-fin-retry="' + valEsc(view) + '">Tentar novamente</button>';
  var rb = tab.querySelector('[data-fin-retry]');
  if (rb) rb.addEventListener('click', function() {
    tab.innerHTML = '<span class="loading">⏳ Carregando…</span>';
    // [v2.2.1.10] the retry re-kicks NOW — ?retry=1 forces the
    // server past the fresh-failure grace window (the button must
    // never read broken for the window's whole life).
    _finForceRetry[ticker + ':' + view] = true;
    // the retry rides the pane's own init (its fetch + render path —
    // the same one a fresh boot takes).
    if (view === 'main') initFinVisaoGeral(ticker);
    else if (view === 'trajetoria') initFinTrajetoria(ticker);
    else initFinRiscoRetorno(ticker);
  });
}
function finBuildPoll(tab, ticker, view, onReady) {
  var key = ticker + ':' + view;
  var n = (_finBuildPolls[key] || 0) + 1;
  _finBuildPolls[key] = n;
  if (n === 1) {
    tab.innerHTML =
      '<div class="fin-building" role="status" aria-live="polite">' +
      '<div class="fin-building-title">⏳ Calculando os indicadores ' +
        'de ' + esc(ticker) + '</div>' +
      // [v2.2.1.10] THE LIVE ELAPSED — the "how long it takes" line:
      // updates on every poll right under the title.
      '<div class="fin-building-elapsed muted" data-fin-elapsed="1">⏱ ' +
        'calculando há ' + finElapsedTxt(key) + '</div>' +
      '<div class="muted">A primeira visita constrói o payload ' +
        'completo (demonstrações · TTM · indicadores) e pode levar ' +
        'alguns minutos nas fontes cheias — esta página atualiza ' +
        'sozinha quando o cálculo termina.</div>' +
      '<div class="fin-building-note muted">Acompanhe o progresso no ' +
        'log do servidor (a linha "built in …s" nomeia a view e o ' +
        'ticker).</div></div>';
  } else {
    var el = tab.querySelector('[data-fin-elapsed]');
    if (el) el.textContent = '⏱ calculando há ' + finElapsedTxt(key);
  }
  if (n > 240) {   // ~12 min of 3s polls — give up honestly
    clearTimeout(_finBuildTimers[key]);
    finBuildEnd(tab, ticker, view,
      '<div class="error">O cálculo demorou demais — o servidor ainda ' +
      'pode estar construindo (a próxima visita lê o resultado).</div>');
    return;
  }
  clearTimeout(_finBuildTimers[key]);
  _finBuildTimers[key] = setTimeout(function() {
    if (!document.body.contains(tab)) {
      // [v2.2.1.11] openai 7 — THE ABANDONED PANE CLEARS ITS WHOLE
      // CLOCK STATE (the old cleanup stopped the timer but kept the
      // t0 stamp and the poll count): a later visit to the same
      // (ticker, view) reused the abandoned pane's timestamp and
      // reported an inflated ⏱ — and resumed at the old poll count.
      // A fresh visit re-stamps t0 on its own first fetch (the
      // honest whole-walk clock).
      clearTimeout(_finBuildTimers[key]);
      delete _finBuildTimers[key];
      delete _finBuildT0[key];
      delete _finBuildPolls[key];
      return;
    }
    finFetchOverview(ticker, view, tab, onReady);
  }, 3000);
}

window.initFinVisaoGeral = function(ticker) {
  var tab = document.getElementById('tab-fin-visao-geral'); if (!tab) return;
  // [v2.1.7] THE SECTOR-MEDIAN fetch rides in PARALLEL (the Margens
  // benchmark column — the review's ~80% pick): the medians read the
  // payload-cached screener walk (first build is the sector's own,
  // every later one is ⚡), and a failure simply renders no column.
  // [v2.2.1.5] THE SPLIT — this pane asks the SCOPED payload
  // (?view=main: TTM + the latest annual/quarterly periods + the
  // margins chips; the ratios walk + WACC + red flags + the 10y
  // series live on their own subtabs now).
  // [v2.2.1.9] the overview fetch rides finFetchOverview (the cold
  // building pattern) — the medians keep their own parallel fetch.
  // [v2.2.1.9] the medians fetch rides in PARALLEL with the overview
  // (the old Promise.all contract — a cold sector's own walk warms
  // WHILE the overview builds/polls; a sequential fetch would SUM the
  // two cold waits instead of taking the max).
  var mediansP = fetch('/api/webui/tools/comparison/medians?ticker=' +
    encodeURIComponent(ticker))
    .then(function(r) { return r.json(); })
    .catch(function() { return null; });
  finFetchOverview(ticker, 'main', tab, function(data) {
    mediansP.then(function(med) {
      renderFinVisaoGeral(tab, ticker, data,
        (med && med.status === 'ok') ? med : null);
    });
  });
};

function renderFinVisaoGeral(tab, ticker, data, sectorMedians) {
  var ttm = data.ttm || null;
  var annual = data.annual || {};
  var quarterly = data.quarterly || {};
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
  html += finLoadStamp(data);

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
  html += '<div class="reg-table"><div class="reg-title">' + title + '</div>' +
    '<table class="price-table"><thead><tr><th>Indicador</th>' +
    '<th class="th-num">Valor</th>' +
    '<th class="th-num" title="Variação vs o mesmo período um ano antes (Δ 1A — a janela TTM de 12 meses atrás)">Δ 1A</th>' +
    '</tr></thead><tbody>';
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
  html += '</tbody></table></div>';
  // [v2.2.1.5] THE 3-DATA-COLUMN MARGINS TABLE (the user's ask: the
  // "50,60% · 31,83% +18,8 p.p." pile-up becomes one cell per column —
  // Valor · Mediana do setor · Δ vs mediana). The value keeps the
  // profitability/margins ladder chip; the median cell carries the
  // sector tooltip; the Δ is painted green/red. Without medians the
  // two extra columns render "—" honestly.
  var _med = (sectorMedians && sectorMedians.medians) || {};
  var _hasBench = !!(_med['ROE'] || _med['Marg. Líquida'] || _med['Marg. Bruta']
                     || _med['Marg. EBITDA'] || _med['ROA']);
  var mchips = data.margin_chips || {};
  html += '<div class="reg-table"><div class="reg-title">Margens ' + (isTTM ? '(TTM)' : '') + '</div>';
  html += '<table class="price-table fin-marg-table"><thead><tr><th>Indicador</th>' +
    '<th>Valor</th><th title="A mediana das empresas do setor de ' +
    valEsc((sectorMedians && sectorMedians.sector) || '') +
    ' na mesma métrica (a leitura do Comparação)">Setor</th>' +
    '<th title="Valor − mediana do setor, em pontos percentuais">Δ</th></tr></thead><tbody>';
  // [v2.2.1.7] THE MARGINS LADDER ORDER (the user's ask): Bruta →
  // Líquida → Operacional (EBIT) → EBITDA (the DRE's own cascade,
  // gross first, the shareholder's bottom line second).
  html += finRowPct3('Margem Bruta', r.marg_bruta, mchips.marg_bruta, _med, 'Marg. Bruta', _hasBench);
  html += finRowPct3('Margem Líquida', r.marg_liquida, mchips.marg_liquida, _med, 'Marg. Líquida', _hasBench);
  html += finRowPct3('Margem Operacional (EBIT)', r.marg_ebit, mchips.marg_ebit, _med, 'Marg. EBIT', _hasBench);
  html += finRowPct3('Margem EBITDA', r.marg_ebitda, mchips.marg_ebitda, _med, 'Marg. EBITDA', _hasBench);
  html += finRowPct3('ROE', r.roe, mchips.roe, _med, 'ROE', _hasBench);
  html += finRowPct3('ROA', r.roa, mchips.roa, _med, 'ROA', _hasBench);
  html += finRowPct3('ROIC', data.roic, mchips.roic, _med, null, _hasBench);
  html += '</tbody></table></div>';
  // [v1.7.1 fix1] Balanço: Δ column now real — latest TTM (4-quarter average
  // snapshot) vs TTM one year ago, same semantics as the Resultado table.
  // [v2.2.1.7] the header row (the same Indicador · Valor · Δ 1A the
  // Resultado and Margens tables wear — the user's consistency ask).
  html += '<div class="reg-table"><div class="reg-title">Balanço Patrimonial</div>' +
    '<table class="price-table"><thead><tr><th>Indicador</th>' +
    '<th class="th-num">Valor</th>' +
    '<th class="th-num" title="Variação vs o mesmo período um ano antes (Δ 1A)">Δ 1A</th>' +
    '</tr></thead><tbody>';
  html += finRowDelta('Ativo Total', m.ativo_total, prevM.ativo_total);
  html += finRowDelta('Caixa e Equivalentes', m.caixa, prevM.caixa);
  html += finRowDelta('Dívida Bruta', m.divida_bruta, prevM.divida_bruta);
  html += finRowDelta('Dívida Líquida', numSub(m.divida_bruta, m.caixa), numSub(prevM.divida_bruta, prevM.caixa));
  html += finRowDelta('Patrimônio Líquido', m.patrimonio_liquido, prevM.patrimonio_liquido);
  html += '</tbody></table></div>';
  // [v1.7.1 fix1] Fluxo de Caixa: same Δ 1A treatment as Resultado/Balanço
  // (was a hardcoded "—" placeholder column).
  // [v2.2.1.7] the header row (the same Indicador · Valor · Δ 1A the
  // others wear).
  html += '<div class="reg-table"><div class="reg-title">Fluxo de Caixa ' + (isTTM ? '(TTM)' : '') + '</div>' +
    '<table class="price-table"><thead><tr><th>Indicador</th>' +
    '<th class="th-num">Valor</th>' +
    '<th class="th-num" title="Variação vs o mesmo período um ano antes (Δ 1A)">Δ 1A</th>' +
    '</tr></thead><tbody>';
  html += finRowDelta('FCO (Operacional)', m.fco, prevM.fco);
  html += finRowDelta('FCI (Investimento)', m.fci, prevM.fci);
  html += finRowDelta('FCF (FCO+FCI)', numAdd(m.fco, m.fci), numAdd(prevM.fco, prevM.fci));
  html += '</tbody></table></div>';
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
  // [v2.2.1.5] the waterfall's pills drive THIS pane's own _finPeriod
  // (the main subtab's copy — the 10y series live on the Trajetória
  // subtab now; the main copy carries the 1 latest period per mode).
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

  // [v2.2.1.5] THE RED FLAGS POINTER LEFT THE PANE (the user's ask: "we
  // have a tab for that, it isnt needed to have that table") — the
  // full-detail read lives on the financeiro → Red Flags subtab; the
  // Trajetória series moved to its own subtab; the WACC/DuPont/Altman
  // boxes moved to Risco & Retorno.

  tab.innerHTML = html;

  // [v1.7.1 fix2] ONE shared Anual/Trimestral state (tab._finPeriod) now
  // drives the waterfall (the pane's own 1-period copies — the 10y
  // series belong to the Trajetória subtab). Default = Anual when the
  // DFP year exists, Trimestral otherwise.
  tab._finPeriod = {
    annual: annualPeriods, quarterly: quarterlyPeriods,
    yearEndPrices: {},
    mode: annualPeriods.length > 0 ? 'anual' : 'trimestral'
  };
  syncFinPeriodPills(tab);
  if (hasWf) renderFinWaterfall(tab);
}

// ── [v2.2.1.5] THE TRAJETÓRIA SUBTAB — everything that used to live
// below the waterfall on the Visão Geral pane, now its own lazy
// subtab with its own scoped payload (?view=trajetoria: the 10y
// annual + 8 quarterly series + DVA payout + year-end prices) and
// ONE Anual/Trimestral switch that drives EVERY chart and table in
// it (the user's ask: "when the switch changes from anual for
// trimestral, all the data from those charts and tables change in
// sync").
window.initFinTrajetoria = function(ticker) {
  var tab = document.getElementById('tab-fin-trajetoria'); if (!tab) return;
  // [v2.2.1.9] the cold building pattern — finFetchOverview (the
  // shared helper) paints the ⏳ poll pane on a cold miss.
  finFetchOverview(ticker, 'trajetoria', tab, function(data) {
    renderFinTrajetoria(tab, ticker, data);
  });
};

function renderFinTrajetoria(tab, ticker, data) {
  var annualPeriods = (data.annual || {}).periods || [];
  var quarterlyPeriods = (data.quarterly || {}).periods || [];
  var dvaRows = (data.dva_payout && data.dva_payout.rows) || [];
  var hasAny = annualPeriods.length > 0 || quarterlyPeriods.length > 0;
  var html = '';
  if (!hasAny) {
    tab.innerHTML = '<div class="cart-empty"><h3>Sem histórico disponível</h3>' +
      '<p>Nenhuma série anual (DFP) ou trimestral (ITR) sincronizada para ' +
      esc(ticker) + ' — sincronize as fontes CVM e volte.</p></div>';
    return;
  }
  if (data.cache_note) {
    html += '<div class="fin-cache-note"><span class="fin-cache-bolt">⚡</span> ' + esc(data.cache_note) + '</div>';
  }
  html += finLoadStamp(data);

  // THE MASTER SWITCH — one pill group at the top owns the mode; every
  // chart and table below reads tab._finPeriod.mode and re-renders
  // together (the old per-card pills left cards behind each other).
  html += '<div class="fin-traj-switch"><span class="reg-title" style="margin:0;">Período</span>' +
    '<div class="prov-pills fin-period-pills">' +
    '<button type="button" class="prov-pill" data-fp-mode="anual">Anual</button>' +
    '<button type="button" class="prov-pill" data-fp-mode="trimestral">Trimestral</button>' +
    '</div></div>';

  // [v2.2.1.6] THE LAYOUT PASS (the user's ask): the THREE charts
  // ride ONE row side by side on desktop (Trajetória · Indicadores ·
  // Qualidade — the old 2+span stacked Qualidade under the pair);
  // below, the Alocação de Capital + Tendência tables share a second
  // row (side by side on wide screens, stacked on mobile), with the
  // charts grid's own bottom margin breathing between the two rows.
  var annForRatios = annualPeriods.slice().reverse();
  var hasRatioTrend = annForRatios.length >= 2 && annForRatios.some(function(p) {
    var mm = p.metrics || {};
    return mm.lucro_liquido != null && mm.patrimonio_liquido;
  }) || quarterlyPeriods.length >= 2;
  var hasFcoLucro = (annForRatios.length >= 2 && annForRatios.some(function(p) {
    return (p.metrics || {}).fco != null;
  })) || (quarterlyPeriods.length >= 2 && quarterlyPeriods.some(function(p) {
    return (p.metrics || {}).fco != null;
  }));

  html += '<div class="fin-traj-grid">';
  html += '<div class="chart-section fin-traj-card">';
  html += '<div class="chart-header"><div class="reg-title" id="fin-traj-title">Trajetória</div></div>';
  html += '<div class="chart-container"><canvas id="fin-trend-chart" aria-label="Trajetória: receita, EBITDA e lucro por período"></canvas></div></div>';
  if (hasRatioTrend) {
    html += '<div class="chart-section fin-traj-card">';
    html += '<div class="chart-header"><div class="reg-title" id="fin-ratios-title">Indicadores na Trajetória</div>' +
      '<div class="prov-pills fin-ratio-pills">' +
      '<button type="button" class="prov-pill is-active" data-fratio="rent">📈 Rentabilidade</button>' +
      '<button type="button" class="prov-pill" data-fratio="margens">💰 Margens</button>' +
      '<button type="button" class="prov-pill" data-fratio="alav">⚖️ Alavancagem</button>' +
      '</div></div>';
    html += '<div class="chart-container"><canvas id="fin-ratios-chart" aria-label="Indicadores por período — rentabilidade, margens e alavancagem"></canvas></div>' +
      '<div class="muted fin-wf-note" data-fratio-note="1"></div></div>';
  }
  if (hasFcoLucro) {
    html += '<div class="chart-section fin-traj-card">';
    html += '<div class="chart-header"><div class="reg-title" id="fin-fco-title">Qualidade dos Lucros — FCO × Lucro</div></div>';
    html += '<div class="chart-container"><canvas id="fin-fco-lucro-chart" aria-label="Fluxo de caixa operacional contra lucro líquido por período"></canvas></div>' +
      '<div class="muted fin-wf-note">FCO acima do lucro = caixa convertendo melhor que o resultado contábil; FCO abaixo por mais de um exercício = acumulação de accruals.</div></div>';
  }
  html += '</div>';

  // Tendência FIRST, then Alocação de Capital — [v2.2.1.8] the user's
  // consistency ask: BOTH modes stack vertically in the same order
  // (the v2.2.1.7 trimestral-only stack graduated to the pane's own
  // layout; the side-by-side pair is retired for anual too).
  // Alocação de Capital + Distribuição por Exercício (annual mode rides
  // the DVA columns; trimestral mode is the FCO/FCI/FCL read — DVA is an
  // annual statement by nature, its columns don't ride quarters).
  html += '<div class="fin-tables-grid">';
  html += '<div class="reg-table fin-trend-card">';
  html += '<div class="fin-trend-head"><div class="reg-title" id="fin-trend-title">Tendência</div></div>';
  html += '<div id="fin-trend-table-wrap"></div>';
  html += '</div>';
  html += '<div class="reg-table fin-alloc-card">';
  html += '<div class="fin-trend-head"><div class="reg-title" id="fin-alloc-title">Alocação de Capital</div></div>';
  html += '<div id="fin-alloc-wrap"></div>';
  html += '</div>';
  html += '</div>';

  tab.innerHTML = html;

  // the pane's shared state — the master switch flips .mode and every
  // renderer below re-reads it.
  tab._finPeriod = {
    annual: annualPeriods, quarterly: quarterlyPeriods,
    yearEndPrices: data.year_end_prices || {},
    dvaRows: dvaRows,
    mode: annualPeriods.length > 0 ? 'anual' : 'trimestral'
  };
  tab._finRatioGroup = 'rent';

  // THE MASTER SWITCH — one delegated handler: flip the mode, re-sync
  // every pill, re-render every chart and table (nothing left behind).
  tab.querySelectorAll('.fin-period-pills .prov-pill').forEach(function(p) {
    p.addEventListener('click', function() {
      var m = p.getAttribute('data-fp-mode');
      if (!m || m === tab._finPeriod.mode) return;
      tab._finPeriod.mode = m;
      renderFinTrajMode(tab);
    });
  });

  renderFinTrajMode(tab);
  initFinRatioPills(tab);
}

// [v2.2.1.5] the one re-render pass the master switch owns — every
// chart, table and title on the Trajetória subtab follows the mode.
// [v2.2.1.8] the tables grid is ALWAYS stacked with Tendência first
// (both modes — the DOM order is the layout; the data-fp-mode attr
// stays as a state hook for any mode-aware consumer).
function renderFinTrajMode(tab) {
  var st = tab._finPeriod; if (!st) return;
  var anual = st.mode === 'anual';
  syncFinPeriodPills(tab);
  var _tablesGrid = tab.querySelector('.fin-tables-grid');
  if (_tablesGrid) _tablesGrid.setAttribute('data-fp-mode', st.mode);
  renderFinTrajChart(tab);
  renderFinRatiosChart(tab, tab._finRatioGroup || 'rent');
  renderFinFcoLucroChart(tab);
  renderFinAllocTable(tab);
  renderFinTrendTable(tab);
  var t;
  t = document.getElementById('fin-ratios-title');
  if (t) t.textContent = 'Indicadores na Trajetória (' + (anual ? 'anual' : 'trimestral') + ')';
  t = document.getElementById('fin-fco-title');
  if (t) t.textContent = 'Qualidade dos Lucros — FCO × Lucro (' + (anual ? 'anual' : 'trimestral') + ')';
  t = document.getElementById('fin-alloc-title');
  if (t) t.textContent = 'Alocação de Capital (' + (anual ? 'anual' : 'trimestral') + ')';
  var note = document.querySelector('[data-fratio-note]');
  if (note) note.textContent = _FIN_RATIO_GROUPS[tab._finRatioGroup || 'rent'].note;
}

// [v2.2.1.5] the Alocação de Capital table — mode-aware: annual rows
// carry the DVA distribution columns (JCP · Dividendos · Retidos ·
// Payout, the years the DFP table doesn't know appended under); the
// trimestral read is the FCO/FCI/FCL walk per quarter (DVA is an
// annual statement — its columns never ride quarters).
function renderFinAllocTable(tab) {
  var st = tab._finPeriod; if (!st) return;
  var wrap = document.getElementById('fin-alloc-wrap');
  if (!wrap) return;
  var anual = st.mode === 'anual';
  var periods = anual
    ? (st.annual || []).slice().reverse()
    : (st.quarterly || []);
  var dvaRows = anual ? (st.dvaRows || []) : [];
  if (!periods.length && !dvaRows.length) {
    wrap.innerHTML = '<div class="loading">Sem dados para esta visão.</div>';
    return;
  }
  var hasDva = dvaRows.length > 0;
  var html = '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
    '<th>' + (anual ? 'Exercício' : 'Trimestre') + '</th>' +
    '<th class="th-num">FCO</th><th class="th-num">FCI</th>' +
    '<th class="th-num">FCL (FCO+FCI)</th>' +
    (hasDva ? '<th class="th-num">JCP</th><th class="th-num">Dividendos</th><th class="th-num">Retidos</th><th class="th-num">Payout</th>' : '') +
    '</tr></thead><tbody>';
  periods.forEach(function(p) {
    var mm = p.metrics || {};
    var fcl = numAdd(mm.fco, mm.fci);
    html += '<tr><td class="cart-name">' + esc(String(p.period || '')) + '</td>' +
      '<td class="val-val">' + fmtCompact(mm.fco) + '</td>' +
      '<td class="val-val">' + fmtCompact(mm.fci) + '</td>' +
      '<td class="val-val"' + (fcl !== null && fcl < 0 ? ' style="color:var(--color-danger)"' : '') + '>' +
      fmtCompact(fcl) + '</td>';
    if (hasDva) {
      var dv = null;
      for (var i = 0; i < dvaRows.length; i++) {
        if (String(dvaRows[i].year) === String(p.year || (p.period || ''))) { dv = dvaRows[i]; break; }
      }
      html += '<td class="val-val">' + (dv && dv.jcp != null ? valNumHtml(fmtCompact(dv.jcp)) : '<span class="muted">—</span>') + '</td>' +
        '<td class="val-val">' + (dv && dv.dividendos != null ? valNumHtml(fmtCompact(dv.dividendos)) : '<span class="muted">—</span>') + '</td>' +
        '<td class="val-val">' + (dv && dv.retidos != null ? valNumHtml(fmtCompact(dv.retidos)) : '<span class="muted">—</span>') + '</td>' +
        '<td class="val-val">' + (dv && dv.payout != null ? valNumHtml((dv.payout * 100).toFixed(1).replace('.', ',') + '%') : '<span class="muted">—</span>') + '</td>';
    }
    html += '</tr>';
  });
  if (hasDva) {
    // DVA years the annual table doesn't carry (older/other basis).
    dvaRows.forEach(function(dv) {
      var known = (st.annual || []).some(function(p) {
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
  }
  html += '</tbody></table></div>';
  html += '<div class="muted fin-wf-note">FCL = FCO + FCI (o caixa livre depois de investir) — o que sobrou paga dividendo, abate dívida ou vira caixa.' +
    (hasDva ? ' JCP/Dividendos/Retidos vêm do DVA de cada exercício; Payout = (JCP + Dividendos) ÷ lucro líquido do exercício.' : '') + '</div>';
  wrap.innerHTML = html;
}

// ── [v2.2.1.5] THE RISCO & RETORNO SUBTAB — the ratios walk's home:
// WACC what-if + DuPont + Altman, one scoped payload (?view=risco —
// the 79-ratio walk + the WACC components pre-fill), three cards side
// by side (the user's "im not sure about the name" — Risco & Retorno
// reads what the three boxes answer: custo de capital, decomposição
// do retorno, risco de distress).
window.initFinRiscoRetorno = function(ticker) {
  var tab = document.getElementById('tab-fin-risco-retorno'); if (!tab) return;
  // [v2.2.1.9] the cold building pattern — finFetchOverview (the
  // shared helper) paints the ⏳ poll pane on a cold miss.
  finFetchOverview(ticker, 'risco', tab, function(data) {
    renderFinRiscoRetorno(tab, ticker, data);
  });
};

function renderFinRiscoRetorno(tab, ticker, data) {
  var ratios = data.ratios || {};
  var html = '';
  if (data.cache_note) {
    html += '<div class="fin-cache-note"><span class="fin-cache-bolt">⚡</span> ' + esc(data.cache_note) + '</div>';
  }
  html += finLoadStamp(data);
  // ── Section 4: Análise de Risco — WACC (what-if) + DuPont + Altman Z ──
  // [WebUI v1.3 fix 2] Single-column tables — the old trailing Δ column was
  // always "—" in these boxes, so it is gone (finRow1/finRowPct1 helpers).
  // [v2.1.7] THE WACC WHAT-IF (the v2.1.2 review's ~60% pick): the card
  // grew an interactive calculator — the official WACC rides the head, the
  // inputs (Ke · Kd · IR · % dívida) re-compute WACC LIVE client-side from
  // the weighted average, and the verdict line reads it against the ROIC
  // (valor criado quando ROIC > WACC). The inputs pre-fill from the
  // registry's own components when the payload carries them.
  // [v2.2.1.5] THE PER-INPUT TOOLTIPS (the user's ask): each input's
  // label explains WHAT it is and WHERE the pre-fill came from.
  var wc = data.wacc_components || null;
  var waccOfficial = ratios.wacc;
  var roicVal = data.roic;
  html += '<div class="preco-grid">';
  html += '<div class="reg-table fin-wacc-card">';
  html += '<div class="reg-title">WACC' +
    (waccOfficial !== null && waccOfficial !== undefined
       ? ' — oficial ' + (waccOfficial * 100).toFixed(2).replace('.', ',') + '%' : '') +
    ' <span class="val-info" title="WACC = Ke × E/(D+E) + Kd × (1−IR) × D/(D+E) — o custo do capital que o ROIC precisa superar para criar valor. Mexa nos inputs e o WACC recalcula na hora.">ⓘ</span></div>';
  html += '<div class="fin-wacc-inputs">' +
    '<label title="Ke — custo do capital próprio (CAPM): Selic (livre de risco) + beta × prêmio de risco (5,5%). O pré-fill vem do COE oficial do registro' +
      (wc && wc.coe != null ? ' (' + (wc.coe * 100).toFixed(1).replace('.', ',') + '%)' : '') + '.">Ke %<input type="number" id="wacc-ke" step="0.1" min="0" max="100" value="' +
      ((wc && wc.coe != null ? wc.coe * 100 : 15).toFixed(1)) + '"></label>' +
    '<label title="Kd — custo da dívida antes do imposto: juros pagos ÷ dívida bruta (TTM). O pré-fill vem do Kd oficial' +
      (wc && wc.kd != null ? ' (' + (wc.kd * 100).toFixed(1).replace('.', ',') + '%)' : '') +
      ' — sem dívida, o peso da dívida é 0 e o Kd não move o WACC.">Kd %<input type="number" id="wacc-kd" step="0.1" min="0" max="100" value="' +
      ((wc && wc.kd != null ? wc.kd * 100 : 10).toFixed(1)) + '"></label>' +
    '<label title="IR — alíquota efetiva de imposto que abate o Kd (o juro é dedutível). O pré-fill é a alíquota efetiva da própria empresa' +
      (wc && wc.tax != null ? ' (' + (wc.tax * 100).toFixed(1).replace('.', ',') + '%' + (wc.tax_default ? ' — padrão do registro' : '') + ')' : '') +
      '.">IR %<input type="number" id="wacc-tax" step="0.5" min="0" max="100" value="' +
      ((wc && wc.tax != null ? wc.tax * 100 : 34.0).toFixed(1)) + '"></label>' +
    '<label title="% Dívida — o peso da dívida no capital total: D ÷ (D + E), com D = dívida bruta e E = valor de mercado (preço × ações). O pré-fill vem da estrutura oficial' +
      (wc && wc.d_weight != null ? ' (' + (wc.d_weight * 100).toFixed(0) + '%)' : '') + '.">% Dívida<input type="number" id="wacc-dw" step="1" min="0" max="100" value="' +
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

  tab.innerHTML = html;
  initFinWaccWhatIf(tab, waccOfficial, roicVal);
}

// ── [v2.1.7] Indicadores na Trajetória — ROE · D/E · Giro per year ──────
// [v2.2.1.3] THE THREE GROUPS (the user's ask: charts showing the data
// changing over time on the companies pages): 📈 Rentabilidade (ROE ·
// ROA · Giro) · 💰 Margens (Bruta · EBITDA · EBIT · Líquida) · ⚖️
// Alavancagem (D/E bruta · D/E líquida · Payout). The values read the
// annual payload's OWN per-year ratios first (p.ratios — the server's
// numbers), with the client-side recomputation (the metrics pair) as
// the fallback when a ratio is absent; every line toggles via the
// legend's own click, and the group pills re-render client-side (no
// refetch — the payload already carries everything).
var _FIN_RATIO_GROUPS = {
  // [v2.2.1.5] the notes are mode-neutral now (the Trajetória subtab's
  // master switch renders them under both Anual and Trimestral).
  // [v2.2.1.13] THE CLIENT FALLBACKS' DENOMINATOR GATES (claude's
  // standing review on the fin ratios — the v2.2.1.3 bug class): a
  // falsy-only gate accepted NEGATIVE denominators, so a loss-year's
  // −100 lucro over −50 PL answered ROE +200% and a 300 debt over −50
  // PL answered D/E −600% — a wrong sign on a headline ratio whenever
  // the server's own ratio was absent. The fallbacks now require the
  // POSITIVE denominators (PL > 0 · ativo > 0 · receita > 0); the
  // server's own number always wins when present.
  rent: {
    note: 'ROE = lucro ÷ PL · ROA = lucro ÷ ativo · Giro = receita ÷ ' +
          'ativo — um ponto por período da visão ativa. Clique na legenda ' +
          'para ligar/desligar cada linha; o grupo troca pelos botões acima.',
    lines: [
      { label: 'ROE (%)', color: '#0d9488',
        fn: function(p) { return _finRatioOf(p, 'roe',
          function(mm) { return (mm.lucro_liquido != null
            && mm.patrimonio_liquido > 0)
            ? mm.lucro_liquido / mm.patrimonio_liquido : null; }); } },
      { label: 'ROA (%)', color: '#6366f1',
        fn: function(p) { return _finRatioOf(p, 'roa',
          function(mm) { return (mm.lucro_liquido != null
            && mm.ativo_total > 0)
            ? mm.lucro_liquido / mm.ativo_total : null; }); } },
      { label: 'Giro do ativo (%)', color: '#f59e0b',
        fn: function(p) { return _finRatioOf(p, null,
          function(mm) { return (mm.receita_liquida != null
            && mm.ativo_total > 0)
            ? mm.receita_liquida / mm.ativo_total : null; }); } },
    ] },
  margens: {
    note: 'Margem = cada subtotal da DRE ÷ a receita líquida do ' +
          'período — Bruta · EBITDA · EBIT · Líquida, um ponto por ' +
          'período da visão ativa. Clique na legenda para ligar/desligar ' +
          'cada linha.',
    lines: [
      { label: 'Margem Bruta (%)', color: '#10b981',
        fn: function(p) { return _finRatioOf(p, 'marg_bruta',
          function(mm) { return (mm.lucro_bruto != null
            && mm.receita_liquida > 0)
            ? mm.lucro_bruto / mm.receita_liquida : null; }); } },
      { label: 'Margem EBITDA (%)', color: '#0d9488',
        fn: function(p) { return _finRatioOf(p, 'marg_ebitda',
          function(mm) { return (mm.ebitda != null
            && mm.receita_liquida > 0)
            ? mm.ebitda / mm.receita_liquida : null; }); } },
      { label: 'Margem EBIT (%)', color: '#f59e0b',
        fn: function(p) { return _finRatioOf(p, 'marg_ebit',
          function(mm) { return (mm.ebit != null
            && mm.receita_liquida > 0)
            ? mm.ebit / mm.receita_liquida : null; }); } },
      { label: 'Margem Líquida (%)', color: '#a855f7',
        fn: function(p) { return _finRatioOf(p, 'marg_liquida',
          function(mm) { return (mm.lucro_liquido != null
            && mm.receita_liquida > 0)
            ? mm.lucro_liquido / mm.receita_liquida : null; }); } },
    ] },
  alav: {
    note: 'D/E bruta = dívida bruta ÷ PL · D/E líquida = dívida líquida ÷ ' +
          'PL · Payout = (JCP + dividendos) ÷ lucro líquido — um ponto ' +
          'por período da visão ativa. Clique na legenda para ligar/desligar ' +
          'cada linha.',
    lines: [
      { label: 'D/E bruta (%)', color: '#dc2626',
        fn: function(p) { return _finRatioOf(p, 'divida_bruta_pl',
          function(mm) { return (mm.divida_bruta != null
            && mm.patrimonio_liquido > 0)
            ? mm.divida_bruta / mm.patrimonio_liquido : null; }); } },
      { label: 'D/E líquida (%)', color: '#f97316',
        fn: function(p) { return _finRatioOf(p, 'divida_liquida_pl',
          function(mm) { return (mm.divida_liquida != null
            && mm.patrimonio_liquido > 0)
            ? mm.divida_liquida / mm.patrimonio_liquido : null; }); } },
      { label: 'Payout (%)', color: '#0ea5e9',
        fn: function(p) { return _finRatioOf(p, 'payout', null); } },
    ] },
};

// the per-period ratio read — the payload's own ratio first (the
// server's number), the client-side recomputation (or null) as the
// fallback; every answer × 100 (the chart renders percents).
function _finRatioOf(p, key, fallback) {
  var r = p.ratios || {};
  var v = null;
  if (key && r[key] != null && isFinite(Number(r[key]))) {
    v = Number(r[key]);
  } else if (fallback) {
    v = fallback(p.metrics || {});
  }
  return (v === null || v === undefined || !isFinite(v)) ? null : v * 100;
}

function renderFinRatiosChart(tab, group) {
  var canvas = document.getElementById('fin-ratios-chart');
  if (!canvas) return;
  // [v2.2.1.5] mode-aware: the master switch drives the periods the
  // lines read — annual (reversed to oldest-first) or the standalone
  // quarters (already oldest-first). The quarterly payload carries
  // its own per-period ratios (the server's numbers) + the metrics
  // pairs the fallback recomputes from.
  var st = tab._finPeriod || {};
  var periods = st.mode === 'trimestral'
    ? (st.quarterly || [])
    : (st.annual || []).slice().reverse();   // oldest-first
  // [v2.2.1.6] openai 2 — THE STALE-CHART KILL: the early `return`
  // left the ANNUAL chart painted under a TRIMESTRAL selection (an
  // empty quarterly series is its own honest sentence, not last
  // year's chart). The canvas ↔ message swap mirrors renderFinTrajChart.
  if (!periods.length) {
    if (canvas._chart) { canvas._chart.destroy(); canvas._chart = null; }
    canvas.replaceWith((function() {
      var d = document.createElement('div');
      d.className = 'loading'; d.id = 'fin-ratios-chart';
      d.textContent = 'Sem indicadores para esta visão.';
      return d;
    })());
    return;
  }
  // Rebuild the canvas when toggling back from a no-data swap.
  if (canvas.tagName !== 'CANVAS') {
    var rc = document.createElement('canvas');
    rc.id = 'fin-ratios-chart';
    rc.setAttribute('aria-label', 'Indicadores por período — rentabilidade, margens e alavancagem');
    canvas.replaceWith(rc);
    canvas = rc;
  }
  var g = _FIN_RATIO_GROUPS[group] || _FIN_RATIO_GROUPS.rent;
  var labels = periods.map(function(p) { return p.period || ''; });
  var datasets = g.lines.map(function(line) {
    return {
      label: line.label,
      data: periods.map(function(p) {
        var v = line.fn(p);
        return (v === null || v === undefined || !isFinite(v)) ? null : v;
      }),
      borderColor: line.color, backgroundColor: line.color,
      borderWidth: 2, pointRadius: 3, tension: 0.25, fill: false,
      // [v2.2.1.13] claude's standing Payout note — the bridging gap
      // ride: every other line may bridge over a missing year, but
      // Payout deliberately reads null on loss years (the server
      // refuses the ratio — a negative denominator is not a payout);
      // a spanGaps bridge would draw a fabricated payout ACROSS the
      // loss years the line exists to stay honest about.
      spanGaps: line.label.indexOf('Payout') < 0,
    };
  });
  var th = chartTheme();
  if (canvas._chart) canvas._chart.destroy();
  canvas._chart = new Chart(canvas.getContext('2d'), {
    type: 'line',
    data: { labels: labels, datasets: datasets },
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

// [v2.2.1.3] the group pill switcher — one click re-renders the card's
// lines (client-side, no refetch) and swaps the formula note; the pill
// state rides the tab element itself (the renderFinRatiosChart caller
// passes the current group).
function initFinRatioPills(tab) {
  var card = document.querySelector('.fin-ratio-pills');
  if (!card || card._booted) return;
  card._booted = true;
  card.addEventListener('click', function(e) {
    var b = e.target && e.target.closest
      ? e.target.closest('[data-fratio]') : null;
    if (!b) return;
    var group = b.getAttribute('data-fratio');
    if (!group || !_FIN_RATIO_GROUPS[group]) return;
    Array.prototype.forEach.call(
      card.querySelectorAll('[data-fratio]'), function(p) {
        p.classList.toggle('is-active', p === b);
      });
    renderFinRatiosChart(tab, group);
    var note = document.querySelector('[data-fratio-note]');
    if (note) note.textContent = _FIN_RATIO_GROUPS[group].note;
  });
}

// ── [v2.1.7] Qualidade dos Lucros — FCO (bars) × Lucro Líquido (line) ───
// [v2.2.1.5] mode-aware (the Trajetória subtab's master switch owns
// the periods — annual exercises or standalone quarters).
function renderFinFcoLucroChart(tab) {
  var canvas = document.getElementById('fin-fco-lucro-chart');
  if (!canvas) return;
  var st = tab._finPeriod || {};
  var periods = st.mode === 'trimestral'
    ? (st.quarterly || [])
    : ((st.annual) || []).slice().reverse();
  // [v2.2.1.6] openai 2 — THE STALE-CHART KILL (the ratios chart's own
  // fix): an empty series for the mode clears the chart + answers its
  // own sentence; the canvas rebuilds when the mode has data again.
  if (!periods.length) {
    if (canvas._chart) { canvas._chart.destroy(); canvas._chart = null; }
    canvas.replaceWith((function() {
      var d = document.createElement('div');
      d.className = 'loading'; d.id = 'fin-fco-lucro-chart';
      d.textContent = 'Sem dados de FCO × Lucro para esta visão.';
      return d;
    })());
    return;
  }
  if (canvas.tagName !== 'CANVAS') {
    var fc = document.createElement('canvas');
    fc.id = 'fin-fco-lucro-chart';
    fc.setAttribute('aria-label', 'Fluxo de caixa operacional contra lucro líquido por período');
    canvas.replaceWith(fc);
    canvas = fc;
  }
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

// [v2.2.1.5] THE 3-DATA-COLUMN MARGINS ROW (the user's ask — the old row
// piled "50,60% · 31,83% +18,8 p.p." into ONE cell): Valor (chip when the
// ladder has it) · Mediana do setor (the sector tooltip) · Δ vs mediana
// (green/red p.p.). Without medians the extra two cells read "—".
function finRowPct3(label, value, chip, med, medLabel, hasBench) {
  var v = value !== null && value !== undefined ? (value * 100).toFixed(2).replace('.', ',') + '%' : '—';
  var inner = (chip && chip.bg)
    ? '<span class="dpa-chip" style="background:' + safeColor(chip.bg) +
      ';color:' + safeColor(chip.color) + '"' +
      (chip.range ? ' title="Faixa: ' + valEsc(chip.range) + '"' : '') + '>' + valEsc(v) + '</span>'
    : v;
  var medCell = '<span class="muted">—</span>';
  var dCell = '<span class="muted">—</span>';
  var m = medLabel ? med[medLabel] : null;
  if (hasBench && m && m.fmt) {
    medCell = '<span class="fin-bench-med" title="Mediana do setor">' + valEsc(m.fmt) + '</span>';
    if (m.raw !== null && m.raw !== undefined && value !== null && value !== undefined) {
      var dpp = (value - m.raw) * 100;
      dCell = '<span style="color:' +
        (dpp >= 0 ? 'var(--color-success)' : 'var(--color-danger)') + '">' +
        (dpp >= 0 ? '+' : '−') + Math.abs(dpp).toFixed(1).replace('.', ',') + ' p.p.</span>';
    }
  }
  return '<tr><td>' + label + '</td><td class="val">' + inner + '</td>' +
    '<td class="val">' + medCell + '</td><td class="pct">' + dCell + '</td></tr>';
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

// [v2.2.1.5] finPeriodPillsHtml removed — the ONE master switch on the
// Trajetória subtab renders its pills inline (renderFinTrajetoria); the
// Visão Geral pane keeps only its own waterfall pills (data-wf-mode).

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

