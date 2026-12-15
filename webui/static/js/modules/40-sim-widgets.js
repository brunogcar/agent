// ═══ [v2.2.0.13] 🧪 SIMULAR — THE PAINEL'S WHAT-IF WIDGET ═══════════════
// The user's ask: "🏠 Painel > ⚙️ Configurações > 🔧 Gerenciar Painel >
// ⚠️ Avisos — add 🧪 Simular card (widget)". The Carteira's own 🧪
// panel section, promoted to a home-grid card (the ⚠️ Avisos family):
// the SAME operation rows (ativo · vender/comprar · qtd · preço-vazio-
// =cotação-atual · ❌), the SAME 🧹 Limpar + ➕ Operação + 🧪 Simular
// actions, the SAME KPI before→after+Δ reads and totals — running
// against the WHOLE book (scope "all") through the same /simulate
// endpoint. The rows persist in localStorage (a reload keeps the
// standing operations); a result with AUTO-PRICED trades re-runs
// silently every 30s so the read follows the market (the user's ask:
// "as i didnt set price, i want it to continue updating prices for
// the ativos, so i can see when its on the point to make the deals").
// [v2.2.1.1] THE PER-ACCOUNT SIM STORE — ONE HOME for both surfaces
// (the user's ask: "not only the operations, but the calculations per
// account are saved kept" + "on the widget we dont add/remove
// operations, we just display the simulations from carteiras, atm its
// not even loading the ones i have saved"): every scope ("all" ·
// "user:{id}" · "account:{id}") keeps its OWN rows AND its last
// RESULT (the whole calculations payload — KPIs, totals, the trades
// table, the auto-priced set), saved until cleared. The carteira's
// 🧪 section writes it; the Painel's widget reads it. localStorage
// key cartSimState; the v1 keys (cartSimRows · homeSimRows ·
// homeSimScope) migrate in — nothing is lost.
var _CART_SIM_KEY = 'cartSimState';
var _cartSimStore = null;
var _cartSimNormRows = function(arr) {
  // the schema fence (the v2.2.1.0 contract — every row keeps ONLY
  // the four known string fields, the type defaults to sell, the
  // list caps at 20; a malformed ROW is dropped, never the whole
  // standing set — openai's parser note).
  return (Array.isArray(arr) ? arr : [])
    .filter(function(r) { return r && typeof r === 'object'; })
    .slice(0, 20)
    .map(function(r) {
      return {
        ticker: String(r.ticker || '').slice(0, 12).toUpperCase(),
        type: (r.type === 'buy') ? 'buy' : 'sell',
        qty: String(r.qty == null ? '' : r.qty).slice(0, 24),
        price: String(r.price == null ? '' : r.price).slice(0, 24),
      };
    });
};
// [v2.2.1.2] THE RESULT'S OWN SCHEMA FENCE (openai #5 — _cartSimGet
// accepted slot.result as ANY object, so a hand-edited store broke the
// renderer): a result rides ONLY when it is a plain object answering
// ok===true, and only the known keys survive (kpis/totals/trades/
// notes/auto_tickers — every one coerced to its shape).
function _cartSimNormResult(j) {
  if (!j || typeof j !== 'object' || j.ok !== true) return null;
  var arr = function(v) {
    return Array.isArray(v) ? v : [];
  };
  return {
    ok: true,
    complete: j.complete === true,
    kpis: arr(j.kpis).filter(function(k) {
      return k && typeof k === 'object';
    }),
    totals: (j.totals && typeof j.totals === 'object') ? j.totals : {},
    trades: arr(j.trades).filter(function(t) {
      return t && typeof t === 'object';
    }),
    notes: arr(j.notes).filter(function(n) {
      return typeof n === 'string';
    }),
    auto_tickers: arr(j.auto_tickers).filter(function(t) {
      return typeof t === 'string';
    }),
  };
}
// [v2.2.1.2] THE ROWS' FINGERPRINT (openai #2 — an EDIT kept the old
// result with a fresh-looking savedAt, so the Painel displayed stale
// KPIs beside newly edited rows): every slot stores the fp its result
// was computed against; a read whose rows' fp differs paints the
// result as desatualizado instead of silently trusting it.
function _cartSimFp(rows) {
  return _cartSimNormRows(rows).map(function(r) {
    return [r.ticker, r.type, r.qty, r.price].join('|');
  }).join(';');
}
function _cartSimLoad() {
  if (_cartSimStore) return _cartSimStore;
  var s = null;
  try {
    var raw = localStorage.getItem(_CART_SIM_KEY);
    if (raw) {
      var p = JSON.parse(raw);
      if (p && p.v === 2 && p.perScope && typeof p.perScope === 'object') {
        s = p;
      }
    }
  } catch (e) { s = null; }
  if (!s) s = { v: 2, scope: 'all', perScope: {} };
  // the v1 migration — the carteira's shared rows (cartSimRows) seed
  // the consolidated scope; the old home widget's own rows + its
  // saved account seed the per-account slot. Old keys stay (nothing
  // is deleted until the user clears the ops themselves).
  if (!Object.keys(s.perScope).length) {
    var seed = function(k) {
      try {
        var raw2 = localStorage.getItem(k);
        if (!raw2) return null;
        var rows = _cartSimNormRows(JSON.parse(raw2));
        return rows.length ? { rows: rows, result: null, fp: '', savedAt: '' }
                           : null;
      } catch (e) { return null; }
    };
    var all = seed('cartSimRows');
    if (all) s.perScope.all = all;
    var hscope = '';
    try {
      hscope = String(localStorage.getItem('homeSimScope') || '')
        .slice(0, 64);
    } catch (e) { /* storage disabled */ }
    var home = seed('homeSimRows');
    if (home) {
      if (hscope && hscope !== 'all') {
        s.perScope['account:' + hscope] = home;
      } else if (!all) {
        s.perScope.all = home;
      } else {
        // [v2.2.1.2] NO SILENT DROP (openai #1 — when both v1 keys
        // existed the home rows were discarded without a word): the
        // home widget's rows APPEND to the consolidated scope,
        // skipping the ones already standing (the 4-field dedupe).
        var seen = {};
        s.perScope.all.rows.forEach(function(r) {
          seen[[r.ticker, r.type, r.qty, r.price].join('|')] = true;
        });
        home.rows.forEach(function(r) {
          var k = [r.ticker, r.type, r.qty, r.price].join('|');
          if (!seen[k]) { s.perScope.all.rows.push(r); seen[k] = true; }
        });
        s.perScope.all.rows = s.perScope.all.rows.slice(0, 20);
      }
    }
    s.scope = (hscope && hscope !== 'all')
      ? ('account:' + hscope) : (s.scope || 'all');
  }
  _cartSimStore = s;
  return s;
}
function _cartSimPersist() {
  try {
    localStorage.setItem(_CART_SIM_KEY, JSON.stringify(_cartSimStore));
  } catch (e) { /* private mode */ }
}
// [v2.2.1.2] THE CROSS-TAB FENCE (openai #8 — two tabs ran two
// independent 30s cadences and last-writer-won the localStorage slot):
// another tab's write reloads the shared store here, so both tabs read
// the same state before the next write.
// [v2.2.1.4] THE CONCURRENCY FENCE (openai #8C / deepseek Part B 8.3 —
// the reload was cache invalidation, NOT a fence): an external write
// now also INVALIDATES the pending work of both simulation hosts —
// the generations bump (an in-flight response can never commit against
// the reloaded store) and the cadence timers cancel (the next tick
// re-arms from the fresh state). The widget repaints from its cached
// card data when mounted.
window.addEventListener('storage', function(e) {
  if (!e || e.key !== _CART_SIM_KEY) return;
  _cartSimStore = null;
  _homeSimInvalidate();
  if (typeof window.__bumpSimGenShared === 'function') {
    window.__bumpSimGenShared();
  }
  if (typeof window.__stopSimLiveShared === 'function') {
    window.__stopSimLiveShared();
  }
  var body = document.getElementById('home-sim-body');
  if (body && window.__homeSimCardData) {
    homeSimRenderBody(window.__homeSimCardData);
  }
});
function _cartSimGet(scopeKey) {
  var s = _cartSimLoad();
  var slot = s.perScope[scopeKey];
  if (slot && Array.isArray(slot.rows)) {
    slot.rows = _cartSimNormRows(slot.rows);
    slot.result = _cartSimNormResult(slot.result);
    // the STALE read — a result whose rows were edited afterwards
    // (the fingerprint no longer matches) paints itself desatualizado.
    // [v2.2.1.4] LEGACY UNKNOWN (openai #8B / deepseek Part B 8.2):
    // a result WITHOUT a fingerprint (a v2.2.1.1-era slot that
    // predates the fp field) is stale too — the old truthiness check
    // (slot.fp && …) treated it as fresh, pairing unverifiable numbers
    // with whatever rows stand now. No fingerprint is ever invented;
    // re-run validates.
    slot.stale = !!slot.result &&
      String(slot.fp || '') !== _cartSimFp(slot.rows);
    return slot;
  }
  return { rows: [{ ticker: '', type: 'sell', qty: '', price: '' }],
           result: null, fp: '', savedAt: '', stale: false };
}
function _cartSimSet(scopeKey, rows, result, keepOldResult) {
  var s = _cartSimLoad();
  var prev = s.perScope[scopeKey] || {};
  var norm = _cartSimNormRows(rows);
  var res = (result !== undefined && result !== null)
    ? _cartSimNormResult(result)
    : (keepOldResult ? (prev.result || null) : null);
  // the result rides the store ONLY as plain JSON (a live fetch body
  // is fine — it is a plain object by contract); a corrupt slot never
  // poisons the read (the get normalizes). The fp records WHICH rows
  // the result answers — an edit keeps the old result but leaves the
  // old fp, so the read paints it desatualizado (openai #2).
  s.perScope[scopeKey] = {
    rows: norm,
    result: res,
    fp: (res && res.ok) ? _cartSimFp(norm)
      : (keepOldResult ? (prev.fp || '') : ''),
    savedAt: new Date().toISOString(),
  };
  _cartSimPersist();
}
function _cartSimDropResult(scopeKey) {
  var s = _cartSimLoad();
  var slot = s.perScope[scopeKey];
  if (slot) {
    slot.result = null;
    slot.fp = '';
    _cartSimPersist();
  }
}
// ── [v2.2.1.5] THE TWO-SURFACE CADENCE ARBITRATION (the review's P2,
//    both rounds: "one timer per store slot, not per surface") ──
//    The Carteira's runSim and the Painel's widget each armed their OWN
//    30s timer for the SAME scope — two concurrent POSTs for one book.
//    The coordinator owns ONE timer per STORE SLOT: the tick runs ONE
//    POST (surface-agnostic — the slot's saved rows), saves the fresh
//    result into the shared store (the v2.2.1.4 fingerprint fence
//    included), and notifies every subscriber; each surface repaints
//    itself only if it is visible. Both hosts' own fences (the
//    generations) keep their manual paths; this is the standing read.
var _simCadence = { timers: {}, inflight: {}, subs: [] };
// [v2.2.1.5] the carteira's subscription slot — the carteira boot
// re-runs on every HTMX arrival (a fresh closure with a fresh
// renderSimResults); the CURRENT boot's subscription replaces the
// previous one so a tick paints once, never per-boot.
var _simCadenceCarteiraSub = null;
function _simCadenceSetCarteiraSub(fn) {
  if (_simCadenceCarteiraSub) {
    var ix = _simCadence.subs.indexOf(_simCadenceCarteiraSub);
    if (ix >= 0) _simCadence.subs.splice(ix, 1);
  }
  _simCadenceCarteiraSub = fn;
  if (fn) _simCadence.subs.push(fn);
}

// is ANY surface showing this slot? (the widget's body exists with the
// matching scope · the Carteira's sim section is open on it)
// [v2.2.1.6] openai 5 — EXISTENCE ≠ VISIBILITY: the widget's body
// mounting is not the same as the user seeing it (a collapsed/hidden
// ancestor kept the 30s cadence repainting a card nobody watched);
// the home widget now also requires a RENDERED ancestor chain
// (offsetParent — null under display:none) and the document itself
// visible. Re-arming: the visibilitychange listener below re-arms
// every scope with a standing read the moment the tab comes back.
function _simCadenceVisible(scopeKey) {
  if (document.hidden) return false;
  var body = document.getElementById('home-sim-body');
  // getClientRects(): empty under display:none/hidden ancestors, and
  // honest for position:fixed too (offsetParent lies there).
  if (body && body.getClientRects().length > 0 &&
      (_homeSim.scope || 'all') === scopeKey) return true;
  if (window._sidePanel && window._sidePanel.open &&
      window._sidePanel.sec === 'sim' &&
      typeof window.__cartSimScopeNow === 'function' &&
      window.__cartSimScopeNow() === scopeKey) return true;
  return false;
}

// [v2.2.1.6] the tab's own visibility transition — a hidden tab stops
// the ticks (the predicate above); coming BACK re-arms every scope
// that owns a standing read (one listener, bounded by the store's own
// scope count — never a second timer per slot).
document.addEventListener('visibilitychange', function() {
  if (document.visibilityState !== 'visible') return;
  try {
    Object.keys(_cartSimLoad().perScope || {}).forEach(function(k) {
      _simCadenceArm(k);
    });
  } catch (e) { /* a re-arm never breaks the page */ }
});

// ONE timer per slot — armed only when the slot's saved result rides
// auto-priced rows (the cadence's own reason to exist).
function _simCadenceArm(scopeKey) {
  var slot = _cartSimGet(scopeKey);
  var auto = (slot.result && slot.result.auto_tickers) || [];
  if (!auto.length) return;                      // nothing standing to follow
  if (_simCadence.timers[scopeKey]) return;       // already armed
  _simCadence.timers[scopeKey] = setTimeout(function() {
    delete _simCadence.timers[scopeKey];
    var slotNow = _cartSimGet(scopeKey);
    var autoNow = (slotNow.result && slotNow.result.auto_tickers) || [];
    if (!autoNow.length) return;                  // the standing read ended
    if (!_simCadenceVisible(scopeKey)) return;    // nobody is watching —
                                                  // the surface re-arms on
                                                  // its next render
    _simCadenceRun(scopeKey);
  }, 30000);
}

// stop one slot's timer (null/undefined = every slot — the storage
// invalidation path).
function _simCadenceStop(scopeKey) {
  if (scopeKey) {
    if (_simCadence.timers[scopeKey]) {
      clearTimeout(_simCadence.timers[scopeKey]);
      delete _simCadence.timers[scopeKey];
    }
    return;
  }
  Object.keys(_simCadence.timers).forEach(function(k) {
    clearTimeout(_simCadence.timers[k]);
  });
  _simCadence.timers = {};
}

// THE ONE POST — the slot's saved rows against fresh quotes. The
// request-time fingerprint rides the closure (the v2.2.1.4 commit
// fence): a response whose slot changed under it is discarded for
// persistence; a fresh answer saves and notifies every subscriber.
function _simCadenceRun(scopeKey) {
  if (_simCadence.inflight[scopeKey]) return;    // one request per slot
  var slot = _cartSimGet(scopeKey);
  // [v2.2.1.6] openai 5 — THE FINGERPRINT RIDES THE FULL SLOT SNAPSHOT
  // (complete AND incomplete rows): the old fence computed the POST's
  // fingerprint over the FILTERED rows and compared the response
  // against the WHOLE slot — a slot holding any incomplete row (a
  // ticker without qty) produced different fingerprints, so the
  // cadence's own successful POST was discarded as if the rows had
  // changed. The fence compares like-for-like now: the FULL snapshot
  // before the POST vs the FULL slot after it.
  var snapFp = _cartSimFp(slot.rows || []);
  var rows = (slot.rows || []).filter(function(r) {
    return r && r.ticker && String(r.qty).trim() !== '';
  });
  if (!rows.length) return;
  var trades = [];
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    var q = _hsParseBr(r.qty), p = _hsParseBr(r.price);
    if (!r.ticker || q === null) continue;
    trades.push({ ticker: r.ticker, type: r.type, quantity: q,
                  price: (p === null ? null : p) });
  }
  if (!trades.length) return;
  _simCadence.inflight[scopeKey] = true;
  fetch('/api/webui/portfolio/simulate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ scope: scopeKey === 'all' ? 'all' : scopeKey,
                           trades: trades }),
  }).then(function(r) { return r.json(); }).then(function(j) {
    delete _simCadence.inflight[scopeKey];
    if (!(j && j.ok)) return;
    var cur = _cartSimGet(scopeKey);
    if (_cartSimFp(cur.rows) !== snapFp) return;  // rows changed — the
                                                  // surface's own run owns it
    _cartSimSet(scopeKey, cur.rows, j);
    _simCadence.subs.forEach(function(fn) {
      try { fn(scopeKey, j); } catch (e) { /* one surface's paint never
                                              kills the others */ }
    });
    _simCadenceArm(scopeKey);                    // the standing read rides on
  }).catch(function() {
    delete _simCadence.inflight[scopeKey];
  });
}
function _cartSimSetScope(scopeKey) {
  var s = _cartSimLoad();
  s.scope = String(scopeKey || 'all').slice(0, 64);
  _cartSimPersist();
}
// the scope's own SAVED-OPS count (the account select's own hint —
// which accounts own a standing simulation).
function _cartSimOpsCount(scopeKey) {
  var slot = _cartSimLoad().perScope[scopeKey];
  if (!slot || !Array.isArray(slot.rows)) return 0;
  return slot.rows.filter(function(r) {
    return r && r.ticker && String(r.qty).trim() !== '';
  }).length;
}
// [v2.2.1.2] EVERY SCOPE THAT OWNS SAVED OPS (the widget's own
// selector — the Carteira's simulator saves under "all" · "user:{id}"
// · "account:{id}" and the old widget offered ONLY "all" and the
// accounts, so a user-level simulation never loaded: "i still cant
// load from widged the saved ⭐").
function _cartSimScopesWithOps() {
  var out = {};
  var s = _cartSimLoad();
  Object.keys(s.perScope || {}).forEach(function(k) {
    if (_cartSimOpsCount(k) > 0) out[k] = _cartSimOpsCount(k);
  });
  return out;
}

var _homeSim = { gen: 0, timer: null, scope: null, lastAuto: null };
(function() {
  // [v2.2.1.1] the selected account rides the SHARED store (the old
  // homeSimScope key migrated above); the widget is READ-ONLY now —
  // it displays the simulations the carteira saved (the user's ask:
  // "we just display the simulations from carteiras").
  _homeSim.scope = (_cartSimLoad().scope || 'all');
})();

// [v2.2.1.0] the scope's own KPI subtitle — the account select's
// label reads the scope back ("escopo: todas as contas" vs the
// account's own name).
// [v2.2.1.5] _hsScopeLabel removed — the subtitle line left the
// widget (the user's ask); the account selector itself carries the
// scope now.

// the standalone BR-number parser (the carteira boot's parseBr is
// closure-private — same semantics, compact).
function _hsParseBr(v) {
  var raw = String(v === null || v === undefined ? '' : v).trim();
  if (raw.indexOf(',') < 0 && /^\d+\.\d+$/.test(raw) &&
      !/^\d{1,3}\.\d{3}$/.test(raw)) {
    var dn = parseFloat(raw);
    return isNaN(dn) ? null : dn;
  }
  var s = raw.replace(/\./g, '').replace(',', '.');
  var n = parseFloat(s);
  return isNaN(n) ? null : n;
}

// the Δ read (green up / red down / NO "+" prefix — the round's own
// rule; mirrors the panel section's simDeltaHtml, the zero case
// included: a R$ 0,00 delta wears the neutral tone, never green).
function _hsDeltaHtml(s) {
  if (s === null || s === undefined || s === '') return '';
  var str = String(s);
  var neg = str.indexOf('-') >= 0;
  var nums = str.replace(/[^\d,-]/g, '').replace('.', '').replace(',', '.');
  var n = parseFloat(nums);
  var zero = !isNaN(n) && Math.abs(n) < 0.005;
  var cls = zero ? 'val-zero' : (neg ? 'val-neg' : 'val-pos');
  return '<span class="cart-sim-delta ' + cls + '">' + esc(s) + '</span>';
}


function homeSimCard(card, width) {
  var h = '<div class="home-card home-sim-card painel-w-' +
    valEsc(width || 'medium') +
    '" data-painel-key="sim" data-painel-id="alert:sim"' +
    (card.tooltip ? ' title="' + valEsc(card.tooltip) + '"' : '') + '>' +
    painelDragHandle() +
    painelResizeHandle() +
    painelHideHandle() +
    '<div class="home-card-head"><div class="home-card-title">' +
    valEsc(card.title || '🧪 Simular (what-if)') + '</div>' +
    // [v2.2.1.5] THE SUBTITLE LEFT (the user's ask: remove the "O que
    // acontece se eu vender X a Y? · escopo: … · preço vazio = cotação
    // atual · nada é gravado" line) — the account selector itself
    // carries the scope; the notes live on the Carteira's 🧪 section.
    '</div>' +
    '<div class="home-sim-body" id="home-sim-body"></div></div>';
  return h;
}

// the widget's OWN render pass (renderHome paints the shell; this
// fills the body + wires the events — called after the grid lands).
// [v2.2.1.1] THE READ-ONLY WIDGET (the user's ask: "on the widget we
// dont add/remove operations, we just display the simulations from
// carteiras, atm its not even loading the ones i have saved") — the
// Painel card now DISPLAYS the per-account simulations the Carteira's
// 🧪 section saved (the shared cartSimState store): the account
// select re-scopes the read, the saved OPERATIONS render as a compact
// read-only list, the saved RESULT (the whole calculations payload —
// the KPIs, the totals, the trades table) restores with it, and a 🔄
// re-executar silently re-runs the SAME saved rows against fresh
// quotes (the standing read keeps following the market while the
// auto-priced rows ride it). No add/remove buttons live here anymore.
// [v2.2.1.5] the "salva às HH:MM" helper left with the rerun button
// (the user's ask); the cadence is silent and the status span only
// surfaces on error.

function homeSimRenderBody(cardData) {
  var body = document.getElementById('home-sim-body');
  if (!body) return;
  // [v2.2.1.4] the cached card data — the cross-tab storage fence
  // repaints the widget from this snapshot when another tab writes
  // the shared sim store (openai #8C).
  window.__homeSimCardData = cardData;
  var accounts = (cardData && cardData.accounts) || [];
  var users = (cardData && cardData.users) || [];
  var anyPositions = (cardData && cardData.tickers || []).length > 0 ||
    accounts.some(function(a) {
      return (a.tickers || []).length > 0;
    });
  // [v2.2.1.1] openai Finding B — the account selector ALWAYS renders
  // first (the old build returned the zeroed-account empty BEFORE the
  // select existed, trapping the user inside the empty account).
  var scopeKey = _homeSim.scope || 'all';
  // [v2.2.1.2] THE OFFERED SET (the user's reports: "i still cant load
  // from widged the saved ⭐" — the Carteira saves under user:{id} too
  // and the old selector offered ONLY 'all' + the accounts; "and i see
  // another user, that i have not ⭐ any wallet" — every account of
  // every user rode the select). The selector now offers: 'todas' +
  // EVERY scope that owns saved ops (a user's own slot included, named
  // 👤) + the ⭐ accounts — an unstarred, empty account of another
  // user never rides it.
  var opsBy = _cartSimScopesWithOps();
  var byId = {};
  accounts.forEach(function(a) { byId[a.id] = a; });
  var userById = {};
  users.forEach(function(u) { userById[u.id] = u; });
  var offered = { 'all': true };
  Object.keys(opsBy).forEach(function(k) { offered[k] = true; });
  accounts.forEach(function(a) {
    if (a.watch) offered['account:' + a.id] = true;
  });
  // openai Finding C — the saved scope normalizes against the OFFERED
  // set (a deleted account, a lost ⭐ with no ops — falls back to
  // 'all', never a phantom scope the request still rides).
  if (!offered[scopeKey]) {
    scopeKey = 'all';
    _homeSim.scope = 'all';
    _cartSimSetScope('all');
  }
  var h = '';
  if (accounts.length) {
    h += '<div class="home-sim-scope"><label for="home-sim-acc" ' +
      'class="home-sim-scope-l">Conta:</label>' +
      '<select class="cart-select home-sim-acc" id="home-sim-acc" ' +
      'aria-label="Conta do simulador">' +
      '<option value="all"' + (scopeKey === 'all' ? ' selected' : '') +
        '>Todas as contas' +
        (opsBy.all ? ' (' + opsBy.all + ' op' +
          (opsBy.all === 1 ? '' : 's') + ' salva' +
          (opsBy.all === 1 ? '' : 's') + ')' : '') + '</option>';
    // the 👤 USER scopes that own saved ops — the Carteira's own
    // level ("as contas deste usuário") saves here; the widget reads
    // them now (the "cant load the saved ⭐" fix).
    Object.keys(opsBy).sort().forEach(function(k) {
      if (k.indexOf('user:') !== 0) return;
      var uid = k.slice(5);
      var u = userById[uid] || {};
      h += '<option value="' + esc(k) + '"' +
        (scopeKey === k ? ' selected' : '') + '>👤 ' +
        esc(u.name || 'usuário') + ' — suas contas (' + opsBy[k] +
        ' op' + (opsBy[k] === 1 ? '' : 's') + ' salva' +
        (opsBy[k] === 1 ? '' : 's') + ')</option>';
    });
    // the accounts — ⭐ first, then the ones with saved ops; every
    // option names WHOSE account it is (the user's own report: a
    // nameless "another user" account is noise).
    accounts.filter(function(a) {
      return offered['account:' + a.id];
    }).forEach(function(a) {
      var k = 'account:' + a.id;
      var ops = opsBy[k] || 0;
      var who = a.user_name ? (a.user_name + ' · ') : '';
      h += '<option value="' + esc(a.id) + '"' +
        (scopeKey === k ? ' selected' : '') + '>' +
        (a.watch ? '⭐ ' : '') + esc(who + a.name) +
        ' (' + ((a.tickers || []).length) + ' ativos' +
        (ops ? ' · ' + ops + ' op' + (ops === 1 ? '' : 's') + ' salva'
          + (ops === 1 ? '' : 's') : '') + ')</option>';
    });
    h += '</select></div>';
  }
  if (!anyPositions && !accounts.length) {
    body.innerHTML = h + '<div class="home-alert-empty">' +
      valEsc((cardData && cardData.empty) ||
        'Sem posições abertas — o simulador acende com a primeira posição.') +
      '</div>';
    // [v2.2.1.3] THE WIRING rides EVERY path now (the real fix below).
    _hsWireSimBody(cardData);
    return;
  }
  // the scope's OWN saved read (rows + result) — the shared store
  var slot = _cartSimGet(scopeKey);
  var rows = (slot.rows || []).filter(function(r) {
    return r && r.ticker && String(r.qty).trim() !== '';
  });
  if (!rows.length) {
    body.innerHTML = h + '<div class="home-alert-empty">' +
      'Nenhuma simulação salva ' + (scopeKey === 'all'
        ? 'no escopo consolidado'
        : (scopeKey.indexOf('user:') === 0
          ? 'neste usuário' : 'nesta conta')) +
      ' — crie as operações no 🧪 Simular da 💼 Carteira; elas ficam ' +
      'salvas aqui por conta até serem limpas.</div>';
    // [v2.2.1.3] THE REAL FIX (the user's bug: "the widget selects the
    // account — '⭐ Jésus · 350417-4 (8 ativos · 5 ops salvas)' — but
    // never displays the saved data"): the account select RENDERED in
    // this empty state (it rides `h`) but its change listener lived at
    // the function's tail — AFTER this early return — so picking an
    // account with saved ops did NOTHING (the select kept the pick,
    // the body kept the empty state). The wiring now runs on EVERY
    // render path (the empty states included), through the shared
    // _hsWireSimBody helper.
    _hsWireSimBody(cardData);
    return;
  }
  // [v2.2.1.4] THE OPERATIONS LIST LEFT THE WIDGET (the user's ask: "no
  // need to display the top operations" — the saved ops stay readable
  // in the results table below (Ativo · Op. · Qtd · Preço), and the
  // Carteira's own 🧪 section keeps the full read; the widget's 2-
  // column card now spends its height on the KPIs + the table).
  // [v2.2.1.5] THE RERUN BUTTON + "SALVA ÀS" LEFT TOO (the user's ask:
  // remove the "🔄 Re-executar / salva às 18:59" pair) — the cadence
  // still re-runs auto-priced rows silently (30s ticks) and the
  // Carteira's own 🧪 section owns the manual run; a status span stays
  // (hidden until it carries an error/staleness note the fence writes).
  h += '<div class="cart-sim-actions"><span class="cart-note-line" data-hs-savedat="1"' +
    ' style="display:none;"></span></div>';
  // [v2.2.1.2] THE STALE BADGE (openai #2) — the rows were edited in
  // the Carteira after this result was saved: the saved numbers stay
  // (the user's ask) but they read as desatualizado, never as fresh.
  if (slot.stale) {
    h += '<p class="cart-note-line cart-sim-stale">⚠️ Resultado ' +
      'desatualizado — as operações mudaram na Carteira depois da ' +
      'última execução (Re-executar atualiza).</p>';
  }
  h += '<div data-hs-results="1"' +
    (slot.stale ? ' data-hs-stale="1"' : '') + '></div>';
  body.innerHTML = h;
  // the saved result restores (the user's ask: "not only the
  // operations, but the calculations per account are saved kept")
  var resB = body.querySelector('[data-hs-results]');
  if (slot.result && resB) {
    resB.innerHTML = _homeSimResultsHtml(slot.result);
    _homeSim.lastAuto = (slot.result.auto_tickers || []);
  } else {
    _homeSim.lastAuto = null;
  }
  // [v2.2.1.0] F1 (mistral, the v2.2.0.13 review) — the restore
  // re-arms the cadence with the LAST AUTO SET (a refreshPainel
  // rebuild keeps the market follow alive); the timer captures the
  // generation + scope (openai Finding D, the v2.2.1.1 fence).
  if (slot.result && (_homeSim.lastAuto || []).length) {
    _homeSimArmLive(cardData, { auto_tickers: _homeSim.lastAuto || [] });
  }
  _hsWireSimBody(cardData);
}

// [v2.2.1.3] THE SHARED WIRING — the account select's change handler
// and the 🔄 Re-executar button attach on EVERY render path (the
// empty states included). The user's bug was exactly here: the
// listener lived at homeSimRenderBody's tail, so the empty state's
// select was a dead pick. The handler accepts the option's value as
// a full scope key when it is one ('all' · 'user:{id}' ·
// 'account:{id}') and prefixes only BARE account ids (the account
// options carry the bare id).
function _hsWireSimBody(cardData) {
  var body = document.getElementById('home-sim-body');
  if (!body) return;
  // [v2.2.1.5] the rerun button left with the "salva às" pair (the
  // user's ask) — the manual run lives on the Carteira's own 🧪
  // section; the widget's silent cadence re-runs the auto-priced rows.
  var accSel = body.querySelector('#home-sim-acc');
  if (accSel) accSel.addEventListener('change', function() {
    var v = String(accSel.value || 'all');
    _homeSim.scope = (v === 'all' || v.indexOf('user:') === 0 ||
                     v.indexOf('account:') === 0) ? v : 'account:' + v;
    _cartSimSetScope(_homeSim.scope);
    _homeSimInvalidate();
    homeSimRenderBody(cardData);
    // a standing saved result re-runs silently under the new scope
    var slot2 = _cartSimGet(_homeSim.scope);
    if (slot2.result) _homeSimRun(cardData, true);
  });
}

function _homeSimInvalidate() {
  _homeSim.gen++;
  if (_homeSim.timer) {
    clearTimeout(_homeSim.timer);
    _homeSim.timer = null;
  }
}

// [v2.2.1.1] THE RE-RUN — the saved rows repeat against the selected
// scope's book, the fresh result SAVES BACK into the store (the
// calculations stay saved per account — the whole point), and the
// DOM re-resolves AFTER the response (openai Finding E — a
// refreshPainel rebuild mid-flight left the old captured node
// detached and the fresh answer painted nowhere).
function _homeSimRun(cardData, silent) {
  var scopeKey = _homeSim.scope || 'all';
  var slot = _cartSimGet(scopeKey);
  var rows = (slot.rows || []).filter(function(r) {
    return r && r.ticker && String(r.qty).trim() !== '';
  });
  if (!rows.length) return;
  var trades = [];
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    var q = _hsParseBr(r.qty), p = _hsParseBr(r.price);
    if (!r.ticker || q === null) continue;
    trades.push({ ticker: r.ticker, type: r.type, quantity: q,
                  price: (p === null ? null : p) });
  }
  var body = document.getElementById('home-sim-body');
  if (!body) return;
  if (!trades.length) {
    if (!silent) {
      var msgB = body.querySelector('[data-hs-savedat]');
      if (msgB) { msgB.textContent = 'Preencha a operação na Carteira (ativo e qtd).'; msgB.style.display = ''; }
    }
    return;
  }
  var gen = ++_homeSim.gen;
  var scope = scopeKey === 'all' ? 'all' : scopeKey;   // the full store key IS the API scope
  // [v2.2.1.4] THE COMMIT FENCE (openai #8A — the widget's twin of the
  // Carteira's runSim fence): the request-time rows fingerprint rides
  // the closure; a response whose current slot no longer matches is
  // DISCARDED for persistence (the widget is read-only — the newer
  // saved rows always win, the result stays marked desatualizado).
  var rowsFp = _cartSimFp(rows);
  var resB = body.querySelector('[data-hs-results]');
  if (!silent && resB) resB.innerHTML = '<span class="loading">⏳ Simulando…</span>';
  fetch('/api/webui/portfolio/simulate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ scope: scope, trades: trades }),
  }).then(function(r) { return r.json(); }).then(function(j) {
    if (gen !== _homeSim.gen) return;
    var ok = j && j.ok;
    if (!ok) {
      _homeSim.timer && clearTimeout(_homeSim.timer); _homeSim.timer = null;
      if (silent) return;
      var body2 = document.getElementById('home-sim-body');
      var res2 = body2 && body2.querySelector('[data-hs-results]');
      if (res2) res2.innerHTML = '';
      var savedAt2 = body2 && body2.querySelector('[data-hs-savedat]');
      if (savedAt2) { savedAt2.textContent =
        (j && (j._error || j.error)) || 'Erro.'; savedAt2.style.display = ''; }
      return;
    }
    // [v2.2.1.4] the fence's own check — the saved rows changed under
    // the request (a Carteira edit mid-flight): the answer pairs with
    // the OLD rows and is discarded; the widget re-reads the store.
    var cur = _cartSimGet(scopeKey);
    if (_cartSimFp(cur.rows) !== rowsFp) {
      _homeSim.timer && clearTimeout(_homeSim.timer); _homeSim.timer = null;
      return;
    }
    // the fresh result SAVES (rows + result — the per-account
    // calculations contract)
    _cartSimSet(scopeKey, slot.rows, j);
    var body3 = document.getElementById('home-sim-body');   // re-resolve (openai E)
    var resB3 = body3 && body3.querySelector('[data-hs-results]');
    if (resB3) resB3.innerHTML = _homeSimResultsHtml(j);
    // [v2.2.1.5] the "salva às HH:MM" write left with the rerun button
    // (the user's ask) — the status span stays hidden on success.
    _homeSim.lastAuto = (j.auto_tickers || []);
    _homeSimArmLive(cardData, j);
  }).catch(function() {
    if (gen !== _homeSim.gen) return;
    _homeSim.timer && clearTimeout(_homeSim.timer); _homeSim.timer = null;
    if (!silent) {
      var body4 = document.getElementById('home-sim-body');
      var res4 = body4 && body4.querySelector('[data-hs-results]');
      if (res4) res4.innerHTML = '';
      var savedAt4 = body4 && body4.querySelector('[data-hs-savedat]');
      if (savedAt4) { savedAt4.textContent = 'Erro de rede — tente de novo.'; savedAt4.style.display = ''; }
    }
  });
}

// the same KPI/totals/table markup the panel's own section renders
// (compact card edition — the before→after + the Δ line, the totals
// strip, the trades table).
// [v2.2.1.1] THE COMPACT Op. READ (the user's ask: "to save a bit
// more space and make it fit on right side bar, just place icon ✅
// and tooltip Compra and header Op.") + the price color scheme on
// Preço (the same {pill, text, range} the Ações Última rides).
function _homeSimResultsHtml(j) {
  var h = '<div class="cart-sim-kpis">' +
    (j.kpis || []).map(function(k) {
      return '<div class="cart-sim-kpi"' + (k.tooltip ? ' title="' + esc(k.tooltip) + '"' : '') + '>' +
        '<span class="cart-stat-l">' + esc(k.label) + '</span>' +
        '<span class="cart-sim-vals">' +
          '<span class="cart-sim-before">' + (k.before ? esc(k.before) : '—') + '</span>' +
          '<span class="cart-sim-arrow">→</span>' +
          '<span class="cart-sim-after">' + (k.after ? esc(k.after) : '—') + '</span>' +
        '</span>' +
        (k.delta_br ? '<span class="cart-sim-delta-row">' + _hsDeltaHtml(k.delta_br) + '</span>' : '') +
        '</div>';
    }).join('') + '</div>';
  var tot = j.totals || {};
  // [v2.2.1.2] THE COMPRAS − VENDAS READ (the user's ask: "instead
  // of Σ Δ Lucro realizado i want the difference between compras e
  // vendas") — the operations' own net flow replaces the realized
  // total on the strip (the per-row Lucro realizado keeps its column).
  // [v2.2.2.5] THE DIRECTION FLIPS (the user's ask: "atm its compras
  // - vendas, i want vendas - compras"): Resultado = Σ VENDAS −
  // Σ COMPRAS (the cash read — positivo = saiu mais dinheiro
  // vendendo do que entrou comprando; negativo = aporte líquido) —
  // and the Resultado HIDES when the simulation doesn't carry BOTH
  // sides ("if there isnt both operations, hide resultado"): a
  // one-sided read has no difference to read.
  var hasBuy = (j.trades || []).some(function(t) { return t.type !== 'sell'; });
  var hasSell = (j.trades || []).some(function(t) { return t.type === 'sell'; });
  if (tot.buys_br || tot.sells_br) {
    h += '<div class="cart-sim-totals">' +
      '<span title="O valor total das VENDAS simuladas (Σ qtd × preço)">❌ Vendas: <b>' +
        esc(tot.sells_br || '—') + '</b></span>' +
      '<span title="O valor total das COMPRAS simuladas (Σ qtd × preço)">✅ Compras: <b>' +
        esc(tot.buys_br || '—') + '</b></span>' +
      // [v2.2.1.3] "Compras − Vendas" → "Resultado" (the user's ask —
      // the short label reads as THE bottom line of the strip; the
      // tooltip keeps the math).
      // [v2.2.2.5] vendas − compras + the both-sides gate
      (hasBuy && hasSell
        ? '<span title="O resultado líquido das operações simuladas (Σ vendas − Σ compras — o fluxo de caixa líquido; positivo = mais vendas que compras)">Resultado: <b>' +
            _hsDeltaHtml(tot.flow_br || 'R$ 0,00') + '</b></span>'
        : '') +
      '</div>';
  }
  // [v2.2.1.4] THE WIDGET'S OWN COMPACT TABLE (the user's ask: "is
  // bigger than 2 columns on the widget … make it fit 2 columns") —
  // the full 7-column family (Valor (R$) · Qtd após included) stays
  // on the 💼 Carteira's 🧪 Simular section; the widget's 2-column
  // card keeps the essentials: Ativo · Op. · Qtd · Preço · Lucro
  // realizado (Valor rides the row's tooltip; Qtd após rides the
  // KPIs' after read).
  h += '<div class="cart-table-wrap home-sim-tblwrap"><table class="val-table cart-table home-sim-tbl"><thead><tr>' +
    '<th>Ativo</th><th title="Operação — ❌ venda · ✅ compra">Op.</th><th class="th-num">Qtd</th>' +
    '<th class="th-num">Preço</th>' +
    // [v2.2.1.2] THE Δ LEFT THE HEADER (the user's ask: "remove Δ
    // from Δ Lucro realizado" — the narrow side-panel table fits
    // again, no horizontal scroll) — the column keeps its painted
    // values (no "+" prefix, red/green by sign).
    '<th class="th-num">Lucro realizado</th></tr></thead><tbody>' +
    (j.trades || []).map(function(t) {
      return '<tr title="' + esc(t.ticker) + ' · ' +
          (t.type === 'sell' ? 'venda' : 'compra') +
          ' — valor ' + esc(t.value_br || '—') +
          (t.qty_after_br ? (' · qtd após ' + esc(t.qty_after_br)) : '') +
          '">' +
        '<td class="cart-tk">' + esc(t.ticker) + '</td>' +
        '<td><span class="cart-op-ico" title="' +
          (t.type === 'sell' ? 'Venda' : 'Compra') + '">' +
          (t.type === 'sell' ? '❌' : '✅') + '</span></td>' +
        '<td class="val-val">' + esc(t.qty_br) + '</td>' +
        '<td class="val-val">' + (t.price_color
          ? homePricePill(t.price_color, t.price_br)
          : esc(t.price_br)) + '</td>' +
        '<td class="val-val">' + _hsDeltaHtml(t.delta_realized_br) + '</td></tr>';
    }).join('') + '</tbody></table></div>';
  // [v2.2.1.4] THE ℹ️ NOTES LEFT THE WIDGET (the user's ask: "doenst
  // need to be shown in the widget") — the taxas/nada-foi-gravado/
  // preço-atual notes stay on the 💼 Carteira's 🧪 Simular section.
  return h;
}

// the live cadence — the standing read keeps following the market
// while the auto-priced trades stay empty-priced (30s ticks through
// the same generation + scope fence).
// [v2.2.1.1] openai Finding D — THE TIMER CAPTURES THE FENCE: the
// queued callback used to re-check nothing, so an invalidated
// cadence (an account switch that raced the already-queued tick)
// could still START a new request; the captured generation + scope
// make the late tick a silent no-op (the panel section's own twin).
// [v2.2.1.5] THE ARBITRATION (the review's P2): the widget no longer
// owns its own timer — the SHARED coordinator arms ONE timer per
// store slot; its tick runs ONE POST and notifies the subscribers
// (the widget's own repaint is registered once below, next to
// _homeSim). The generations keep the widget's manual paths fenced.
function _homeSimArmLive(cardData, j) {
  if (_homeSim.timer) { clearTimeout(_homeSim.timer); _homeSim.timer = null; }
  _homeSim.lastAuto = (j && j.auto_tickers) || [];
  _simCadenceArm(_homeSim.scope || 'all');
}

// [v2.2.1.5] the widget's cadence SUBSCRIPTION (registered once): the
// coordinator's fresh answer repaints the results only when the
// widget's body is on screen under the same scope — the Carteira's
// standing POST did the work, nobody re-fetches.
_simCadence.subs.push(function(scopeKey, j) {
  if ((_homeSim.scope || 'all') !== scopeKey) return;
  var body = document.getElementById('home-sim-body');
  if (!body) return;
  var resB = body.querySelector('[data-hs-results]');
  if (resB) resB.innerHTML = _homeSimResultsHtml(j);
});

// ═══ [v2.2.1.12] 💼 CARTEIRA (RESUMO) + 🔥 PROVENTOS ANO × MÊS — THE
// SCOPE-SELECTABLE WIDGETS ═════════════════════════════════════════
// The user's asks: the resumo card "add selection like Simular
// (what-if)" with the renamed/new reads — Resultado (dia) · (mês) ·
// (ano) · (total) + Caixa disponível, "instead of text after value,
// just use it as tooltip", "make it fit in 2 col, 4 lines widgets";
// the 🔥 heatmap "add selection like Simular (what-if)" too. Both
// widgets render their own shell (like homeSimCard) + boot the body
// after the grid lands; the account select re-scopes through the
// portfolio API (/resumo for the six numbers, /proventos for the
// heatmap — the same walks the Carteira owns).
var _homePortScope = 'all';
var _homeHeatScope = 'all';
var _homePortGen = 0;
var _homeHeatGen = 0;

// [v2.2.1.17] U3 — THE PERSISTED SCOPES (the user's report: "after i
// select an ⭐ it doesnt save, i have to select every new load"):
// the chosen scope rides localStorage now — the widget re-opens
// exactly where you left it (the seed below; _hsNormScope still
// fences a gone account/user back to 'all'). One key per widget so
// the resumo and the heatmap keep their own picks.
function _hsLoadScope(storeKey, fallback) {
  try { return localStorage.getItem(storeKey) || fallback; }
  catch (e) { return fallback; }
}
function _hsSaveScope(storeKey, val) {
  try { localStorage.setItem(storeKey, String(val || 'all')); }
  catch (e) { /* private-mode storage — the in-memory pick still rides */ }
}
(function _hsSeedScopes() {
  _homePortScope = _hsLoadScope('webui.scope.port', 'all');
  _homeHeatScope = _hsLoadScope('webui.scope.heat', 'all');
})();

// the shared scope-options builder (the sim widget's own vocabulary —
// Todas as contas + the 👤 user scopes + every account with its
// owner's name, the ⭐ first; the values carry the FULL scope keys).
// [v2.2.1.17] U3 — THE USER'S ASK ("display users 👤 not only the ⭐
// accounts"): the offered set is EVERY user 👤 and EVERY account
// again — a user with no ⭐ account is still a pickable scope, an
// unstarred account too; the ⭐ badge marks the starred ones (the
// starred read first in the accounts group — the favorites stay
// where the eye goes). "Todas as contas" keeps the first slot.
// [v2.2.1.18] U1 (the user's report: "💼 Carteira (resumo) still
// displays all the users, i just want ⭐ carteiras"): the resumo's
// select is starOnly — ONLY the ⭐-starred accounts (no 👤 user scopes,
// no unstarred accounts); the 🔥 heatmap keeps the full catalog (both
// widgets share this builder, the mode picks the set).
// [v2.2.2.0] U2 — "remove the option Todas as contas": starOnly mode
// no longer offers 'all' AT ALL — the resumo's select is ONLY the ⭐
// accounts (the heatmap keeps its own 'all' + full catalog untouched).
function _hsScopeOptions(cur, accounts, users, starOnly) {
  var starFirst = (accounts || []).slice().sort(
    function(a, b) { return (b.watch ? 1 : 0) - (a.watch ? 1 : 0) ||
      String(a.name || '').localeCompare(String(b.name || '')); });
  if (starOnly) starFirst = starFirst.filter(function(a) { return a.watch; });
  var h = '';
  if (!starOnly) {
    h = '<option value="all"' + (cur === 'all' ? ' selected' : '') +
      '>Todas as contas</option>';
    (users || []).forEach(function(u) {
      var k = 'user:' + u.id;
      h += '<option value="' + esc(k) + '"' + (cur === k ? ' selected' : '') +
        '>👤 ' + esc(u.name || 'usuário') + ' — suas contas</option>';
    });
  }
  starFirst.forEach(function(a) {
    var k = 'account:' + a.id;
    var who = a.user_name ? (a.user_name + ' · ') : '';
    h += '<option value="' + esc(k) + '"' + (cur === k ? ' selected' : '') +
      '>' + (a.watch ? '⭐ ' : '') + esc(who + a.name) + '</option>';
  });
  return h;
}

// [v2.2.1.13] the persisted scope normalizes against the OFFERED set
// (a deleted account or a lost ⭐ never leaves a phantom selection the
// fetch still rides — the sim widget's own Finding-C contract).
// [v2.2.1.17] U3 — the offered set is the FULL catalog now (every
// user, every account), so a persisted scope survives an unstarred
// account/user too; only a GONE id fences back to 'all'.
// [v2.2.1.18] U1 — ``starOnly`` mode (the resumo's ⭐-only select):
// a persisted user-scope is gone from the offered set (fenced to
// 'all'), and an account-scope must still BE starred — a lost ⭐
// fences back too (the select never offers what it can't render).
function _hsNormScope(cur, accounts, users, starOnly) {
  // [v2.2.2.0] U2 ("remove the option Todas as contas") + openai M1 on
  // the .18 round, in one fast path: starOnly mode NEVER fences to
  // 'all' — the option no longer exists in the resumo's select. A
  // valid ⭐ account-scope survives; anything else (a user-scope, a
  // lost ⭐, a deleted account, 'all' itself, garbage) lands on the
  // FIRST ⭐ account (the options' own order). With ZERO starred
  // accounts the 'all' consolidated read stays — the select itself
  // hides (nothing to offer) and the card still answers the honest
  // consolidated numbers. The openai M1 pin rides the same path: the ⭐
  // check runs on the MATCHING account only — the .18 bug reset a
  // valid starred selection to 'all' whenever ANY unrelated unstarred
  // sibling followed it in the loop ("it doesn't keep the carteira
  // selected" — the selection flicked back to Todas as contas after
  // every render on mixed portfolios).
  if (starOnly) {
    var stars = (accounts || []).filter(function(a) { return a.watch; })
      .slice().sort(function(a, b) {
        return String(a.name || '').localeCompare(String(b.name || ''));
      });
    if (cur && cur.indexOf('account:') === 0) {
      var want = cur.slice(8);
      for (var i = 0; i < stars.length; i++) {
        if (String(stars[i].id) === String(want)) return cur;
      }
    }
    return stars.length ? 'account:' + stars[0].id : 'all';
  }
  if (!cur || cur === 'all') return 'all';
  var ok = false;
  if (cur.indexOf('user:') === 0) {
    var uid = cur.slice(5);
    (users || []).forEach(function(u) {
      if (String(u.id) === String(uid)) ok = true;
    });
  } else if (cur.indexOf('account:') === 0) {
    var aid = cur.slice(8);
    (accounts || []).forEach(function(a) {
      if (String(a.id) === String(aid)) ok = true;
    });
  }
  return ok ? cur : 'all';
}

// [v2.2.2.1] U-B — THE ONE CONTA: SELECT BUILDER (the user's ask on the
// 🔥 widget: "make this widget carteira selection CONTA:, behave like
// 💼 Carteira (resumo)" — the heatmap's select was the last full-catalog
// one left): the 💼 resumo and the 🔥 heatmap now render the select
// through ONE markup builder in the SAME ⭐-only mode (the ⭐ accounts
// only — no 'Todas as contas', no 👤 user scopes, no unstarred
// accounts), and the select HIDES itself when the book has zero ⭐
// (the consolidated read stays). A pure string builder (no DOM) — the
// node-extracted test kit executes it directly, no browser needed.
function _hsScopeSelect(selId, selCls, ariaLabel, scope,
                         accounts, users, starOnly) {
  if (starOnly && !(accounts || []).some(function(a) { return a.watch; }))
    return '';
  return '<div class="home-sim-scope"><label for="' + selId + '" ' +
    'class="home-sim-scope-l">Conta:</label>' +
    '<select class="cart-select ' + esc(selCls || '') + '" id="' + selId +
    '" aria-label="' + esc(ariaLabel) + '">' +
    _hsScopeOptions(scope, accounts, users, starOnly) +
    '</select></div>';
}

// the 💼 RESUMO shell — the body renders after the grid lands.
function homePortCard(card, width) {
  var h = '<div class="home-card home-port-card painel-w-' +
    valEsc(width || 'medium') +
    '" data-painel-key="port" data-painel-id="alert:port"' +
    (card.tooltip ? ' title="' + valEsc(card.tooltip) + '"' : '') + '>' +
    painelDragHandle() +
    painelResizeHandle() +
    painelHideHandle() +
    '<div class="home-card-head"><div class="home-card-title">' +
    valEsc(card.title || '💼 Carteira (resumo)') + '</div></div>' +
    '<div class="home-port-body" id="home-port-body"></div></div>';
  return h;
}

// the 💼 body — the account select + THE FLAT SIX-CELL GRID (the
// user's v2.2.1.16 revert: the v2.2.1.15 three-metric-groups take —
// the hero pair + the titled Resultados section — read as the
// opposite of the ask and is retired; the pre-v2.2.1.15 contract
// restores: one home-port-grid, every cell the same shape, each
// item's own due_br as the tooltip).
function homePortRenderBody(cardData) {
  var body = document.getElementById('home-port-body');
  if (!body) return;
  window.__homePortCardData = cardData;
  _homePortGen++;   // a re-render fences every in-flight scope fetch
  var accounts = (cardData && cardData.accounts) || [];
  var users = (cardData && cardData.users) || [];
  var items = (cardData && cardData.items) || [];
  var empty = (cardData && cardData.empty) || '';
  // [v2.2.1.13] the persisted scope normalizes against the offered set
  // (a deleted account / a lost ⭐ never rides a phantom scope).
  // [v2.2.1.18] U1 — the resumo's set is the ⭐ accounts.
  // [v2.2.2.0] U2 — no 'Todas as contas' in the set at all: a lost ⭐
  // fences to the FIRST ⭐ account (never back to 'all' — the option
  // is gone), and with zero ⭐ accounts the select hides entirely (the
  // consolidated read stays the honest answer).
  _homePortScope = _hsNormScope(_homePortScope, accounts, users, true);
  // [v2.2.2.1] U-B — the ONE builder (star-only markup + the zero-⭐
  // hide, one home for both carteira widgets).
  var h = _hsScopeSelect('home-port-acc', 'home-port-acc',
                         'Conta do resumo', _homePortScope,
                         accounts, users, true);
  if (empty && !items.length) {
    body.innerHTML = h + '<div class="home-alert-empty">' +
      valEsc(empty) + '</div>';
    _hsWirePortBody(cardData);
    return;
  }
  if (!items.length) {
    body.innerHTML = h + '<div class="home-alert-empty">Sem dados</div>';
    _hsWirePortBody(cardData);
    return;
  }
  h += '<div class="home-port-grid">' + items.map(function(it) {
    var v = valEsc(it.value_br || '—');
    if (it.signed && it.value_br) {
      v = '<span class="' + (String(it.value_br).charAt(0) === '+'
        ? 'val-pos' : (String(it.value_br).charAt(0) === '−'
        ? 'val-neg' : 'val-zero')) + '">' + v + '</span>';
    }
    var tip = (it.code || '') + ': ' + (it.value_br || '—') +
      (it.due_br ? ' · ' + it.due_br : '');
    return '<div class="home-port-cell" title="' + valEsc(tip) + '">' +
      '<span class="home-port-lbl">' + (it.flag || '') + ' ' +
      valEsc(it.code || '') + '</span>' +
      '<span class="home-port-val">' + v + '</span></div>';
  }).join('') + '</div>';
  body.innerHTML = h;
  _hsWirePortBody(cardData);
}

// [v2.2.1.13] THE ONE SCOPED READ (openai 4 + 6): both widgets' scope
// flights — the select's own change AND the boot path's persisted-scope
// re-read — ride this ONE generation-fenced fetch, so a fresh Painel
// payload (always the consolidated "all" seed) never paints its
// numbers under another scope's selection, and every failed JSON
// answer (ok:false / _error — the route's 500 contract) renders the
// honest error state, never "Sem proventos recebidos" on a failed read.
function _hsScopeRead(cardData, kind) {
  var isPort = kind === 'port';
  var gen = isPort ? ++_homePortGen : ++_homeHeatGen;
  var scope = isPort ? _homePortScope : _homeHeatScope;
  var body = document.getElementById(isPort ? 'home-port-body'
                                           : 'home-heat-body');
  if (!body) return;
  var sel = body.querySelector(isPort ? '#home-port-acc' : '#home-heat-acc');
  if (sel) sel.disabled = true;
  var keep = { accounts: cardData.accounts || [],
              users: cardData.users || [] };
  fetch('/api/webui/portfolio/' + (isPort ? 'resumo' : 'proventos') +
        '?scope=' + encodeURIComponent(scope) + '&_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(j) {
      if (gen !== (isPort ? _homePortGen : _homeHeatGen)) return;
      if (sel) sel.disabled = false;
      // the ERROR state — a failed read (ok:false / _error) paints the
      // honest message, never an empty-success read.
      if (!j || j.ok === false || j._error) {
        var err = (j && j._error) || 'Não foi possível ler o escopo.';
        if (isPort) {
          homePortRenderBody({
            accounts: keep.accounts, users: keep.users,
            items: [], empty: err
          });
        } else {
          homeHeatRenderBody({
            accounts: keep.accounts, users: keep.users,
            heatmap: {}, empty: err
          });
        }
        return;
      }
      if (isPort) {
        homePortRenderBody({
          accounts: keep.accounts, users: keep.users,
          items: j.items || [], empty: j.empty || ''
        });
      } else {
        var heat = j.heatmap || {};
        homeHeatRenderBody({
          accounts: keep.accounts, users: keep.users,
          heatmap: heat,
          empty: j.empty || (heat.years && heat.years.length
            ? '' : 'Sem proventos recebidos neste escopo.')
        });
      }
    })
    .catch(function() {
      if (gen !== (isPort ? _homePortGen : _homeHeatGen)) return;
      if (sel) sel.disabled = false;
      // the network failure — the honest error state too.
      if (isPort) {
        homePortRenderBody({
          accounts: keep.accounts, users: keep.users,
          items: [], empty: 'Não foi possível ler o escopo.'
        });
      } else {
        homeHeatRenderBody({
          accounts: keep.accounts, users: keep.users,
          heatmap: {},
          empty: 'Não foi possível ler o escopo.'
        });
      }
    });
}

// the select's change — re-scopes the six numbers through /resumo (a
// superseded flight renders nothing: the generation fence).
function _hsWirePortBody(cardData) {
  var body = document.getElementById('home-port-body');
  if (!body) return;
  var sel = body.querySelector('#home-port-acc');
  if (sel && !sel._portWired) {
    sel._portWired = true;
    sel.addEventListener('change', function() {
      _homePortScope = sel.value || 'all';
      // [v2.2.1.17] U3 — the pick SURVIVES the reload (localStorage)
      _hsSaveScope('webui.scope.port', _homePortScope);
      _hsScopeRead(cardData, 'port');
    });
  }
}

// the 🔥 HEATMAP shell — same pattern (the body renders + wires after
// the grid lands).
function homeHeatCard(card, width) {
  var h = '<div class="home-card home-heat-card painel-w-' +
    valEsc(width || 'medium') +
    '" data-painel-key="div_heat" data-painel-id="alert:div_heat"' +
    (card.tooltip ? ' title="' + valEsc(card.tooltip) + '"' : '') + '>' +
    painelDragHandle() +
    painelResizeHandle() +
    painelHideHandle() +
    '<div class="home-card-head"><div class="home-card-title">' +
    valEsc(card.title || '🔥 Proventos ano × mês') + '</div></div>' +
    '<div class="home-heat-body" id="home-heat-body"></div></div>';
  return h;
}

// the 🔥 body — the account select + the same year × month grid the
// alert family owns (homeAlertBodyHtml's own markup, one home).
function homeHeatRenderBody(cardData) {
  var body = document.getElementById('home-heat-body');
  if (!body) return;
  window.__homeHeatCardData = cardData;
  _homeHeatGen++;   // a re-render fences every in-flight scope fetch
  var accounts = (cardData && cardData.accounts) || [];
  var users = (cardData && cardData.users) || [];
  var hm = (cardData && cardData.heatmap) || {};
  // [v2.2.1.13] the persisted scope normalizes against the offered set
  // (the 💼 body's own contract — a phantom scope never re-fetches).
  // [v2.2.2.1] U-B — the 🔥 heatmap JOINS the 💼 contract (the user's
  // ask: "make this widget carteira selection CONTA:, behave like
  // 💼 Carteira (resumo)"): the normalization runs star-only now (a
  // persisted user-scope/unstarred pick fences to the FIRST ⭐
  // account, never a phantom the select never offered), and the select
  // rides the ONE builder in the same mode.
  _homeHeatScope = _hsNormScope(_homeHeatScope, accounts, users, true);
  var h = _hsScopeSelect('home-heat-acc', 'home-heat-acc',
                         'Conta da heatmap', _homeHeatScope,
                         accounts, users, true);
  if (!hm.years || !hm.years.length) {
    body.innerHTML = h + '<div class="home-alert-empty">' +
      valEsc((cardData && cardData.empty) ||
        'Sem proventos recebidos ainda.') + '</div>';
    _hsWireHeatBody(cardData);
    return;
  }
  var hmax = parseFloat(hm.max) || 0;
  var months = hm.months || ['jan', 'fev', 'mar', 'abr', 'mai', 'jun',
                              'jul', 'ago', 'set', 'out', 'nov', 'dez'];
  h += '<div class="home-card-scroll"><div class="home-heat">' +
    '<table class="home-heat-table"><thead><tr><th></th>' +
    months.map(function(m) { return '<th>' + valEsc(m) + '</th>'; }).join('') +
    '</tr></thead><tbody>';
  hm.years.forEach(function(y) {
    var row = (hm.cells && hm.cells[y]) || [];
    h += '<tr><td class="home-heat-year">' + valEsc(String(y)) + '</td>';
    for (var mi = 0; mi < 12; mi++) {
      var v = row[mi];
      if (v === null || v === undefined) {
        h += '<td class="home-heat-cell is-empty">·</td>';
        continue;
      }
      var t = hmax > 0 ? Math.max(0.06, v / hmax) : 0.06;
      var vBr = String(Math.round(v * 100) / 100).replace('.', ',');
      h += '<td class="home-heat-cell" style="background:' +
        'color-mix(in srgb, var(--color-accent, #0d9488) ' +
        Math.round(10 + t * 62) + '%, transparent)"' +
        ' title="' + valEsc(months[mi] + '/' + String(y) + ': R$ ' + vBr) +
        '">' + (v >= 0.005 ? vBr : '0') + '</td>';
    }
    h += '</tr>';
  });
  h += '</tbody></table></div></div>';
  if (cardData && cardData.note) {
    h += '<div class="home-card-sub home-alert-extra">' +
      valEsc(cardData.note) + '</div>';
  }
  body.innerHTML = h;
  _hsWireHeatBody(cardData);
}

// the select's change — re-scopes the heatmap through /proventos (the
// ONE scoped read above owns the flight + the error states).
function _hsWireHeatBody(cardData) {
  var body = document.getElementById('home-heat-body');
  if (!body) return;
  var sel = body.querySelector('#home-heat-acc');
  if (sel && !sel._heatWired) {
    sel._heatWired = true;
    sel.addEventListener('change', function() {
      _homeHeatScope = sel.value || 'all';
      // [v2.2.1.17] U3 — the pick SURVIVES the reload (localStorage)
      _hsSaveScope('webui.scope.heat', _homeHeatScope);
      _hsScopeRead(cardData, 'heat');
    });
  }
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
  // [v2.2.0.6] the section icons ride the payload (the ⭐ Observados
  // header + the digest header read them; the 🔧 manager's own edit
  // refreshes the page through refreshPainel)
  if (data.icons && typeof data.icons === 'object') {
    window._pnlIcons = Object.assign(
      {}, { macro: '📈', ticker: '📊', ranking: '🃏', star: '⭐',
            ports: '💼', alert: '⚠️', watch: '🔎', digest: '🕰️' },
      data.icons);
  }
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
  // [v2.1.15.5] THE ⭐ CARTEIRAS FAMILY — one card per starred account
  // (the layout's star:{account_id} slice; a stale star id whose data
  // never served drops at the same filter every family rides).
  (data.star_cards || []).forEach(function(c) {
    byId['star:' + (c.account_id || c.key)] = { w: 'star', d: c };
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
    // [v2.2.1.15] openai 4 — THE DEGRADED DIGEST'S OWN NOTE: the
    // held-tickers read failed but the box's own groups (the movers,
    // the DPA grid) may still answer — the payload carries the
    // degraded_book flag and the box paints "resumo parcial" + its
    // why, never the clean-looking empty book it used to (an empty
    // box over a FAILED read read like "nothing happened today").
    var degraded = !!(d && d.degraded_book);
    if ((!d || !d.groups || !d.groups.length) && !degraded) {
      box.hidden = true; box.innerHTML = '';
      return;
    }
    var since = d && d.since && d.since.length >= 10
      ? ' · desde ' + valEsc(d.since.slice(8, 10) + '/' + d.since.slice(5, 7) + '/' + d.since.slice(0, 4))
      : (d && d.first ? ' · primeira visita' : '');
    var dgIcon = (window._pnlIcons && window._pnlIcons.digest) || '🕰️';
    var h = '<div class="home-digest-head"><span class="home-digest-title">' +
      dgIcon + ' O que mudou' + (degraded ? ' · resumo parcial' : '') +
      since + '</span></div><div class="home-digest-body">';
    (d && d.groups || []).forEach(function(g) {
      h += '<div class="home-digest-group">' +
        '<span class="home-digest-group-flag">' + valEsc(g.flag || '') + '</span>' +
        '<span class="home-digest-group-title">' + valEsc(g.title || '') +
        (g.note ? ' <span class="home-digest-group-note">— ' + valEsc(g.note) + '</span>' : '') +
        '</span><span class="home-digest-items">' +
        (g.items || []).map(function(it) {
          if (it.more) return '<span class="home-digest-more">+' + valEsc(String(it.more)) + '</span>';
          // [v2.2.0.2] the user's ask ("also apply color scheme to
          // tickers, and DPA, etc on that exemple"): the ticker wears
          // the tkPill (the ending's own hue — the same scheme the
          // ranking cards wear) and the ✅ Pagamentos per-share values
          // wear the DPA ladder's own chip; the movers carry their
          // asset kind (the new painel.digest_types filter's own
          // badge).
          var code = it.code || '';
          var codeHtml = /^[A-Z][A-Z0-9]{3,5}\d{1,2}[A-Z]?$/.test(code)
            ? tkPillHtml(code)
            : '<b>' + valEsc(code) + '</b>';
          var valHtml = it.value_br
            ? (it.chip && it.chip.bg
                ? ' <span class="dpa-chip" style="background:' +
                  safeColor(it.chip.bg) + ';color:' +
                  safeColor(it.chip.color) + '" title="Faixa de valor (DPA): ' +
                  valEsc(it.chip.range || '') + '">' +
                  valEsc(it.value_br) + '</span>'
                : ' ' + valNumHtml(it.value_br))
            : '';
          var kindHtml = it.kind
            ? ' <span class="digest-kind" title="Tipo de ativo">' +
              valEsc(it.kind.toUpperCase()) + '</span>'
            : '';
          return '<span class="home-digest-item">' + codeHtml +
            valHtml + kindHtml +
            (it.due_br ? ' <span class="muted">' + valEsc(it.due_br) + '</span>' : '') +
            '</span>';
        }).join('') + '</span></div>';
    });
    if (degraded) {
      h += '<div class="home-digest-group"><span class="home-digest-group-flag">⚠️</span>' +
        '<span class="home-digest-group-title">Resumo parcial</span>' +
        '<span class="home-digest-group-note"> — a leitura da carteira falhou; ' +
        'proventos anunciados e cortes de dividendos podem estar faltando ' +
        '(recarregue para tentar de novo)</span></div>';
    }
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
  // [v2.2.1.16] THE COMPOSITE MACHINERY RETIRED WITH THE MONSTER —
  // no _mc child flags, no one-time fit migration, no fit's own PUT:
  // every macro layout entry renders its INDIVIDUAL card again, the
  // packer packs them all, and the user's arrangement is the
  // arrangement (the grid writeback underneath keeps the placements
  // saved). The curated macro widget rides the ⚠️ Avisos family.
  layout.forEach(function(e) {
    var m = byId[e.id];
    if (m.w === 'macro') html += homeMacroCard(m.d, e.width);
    else if (m.w === 'ticker') html += homeTickerCard(m.d, e.width);
    // [v2.1.5 · F4] the ENTRY rides the ranking call (its opts.rows
    // slices the list — see homeCard).
    else if (m.w === 'ranking') html += homeCard(m.d, e.width, e);
    // [v2.1.15.5] the ⭐ account card — its own renderer (the header's
    // day-gain strip + the ranking row family underneath).
    else if (m.w === 'star') html += homeStarCard(m.d, e.width, e);
    // [v2.2.0.13] the 🧪 what-if widget rides its own interactive
    // renderer (the form + results body — the alert family's sim key;
    // the body wires itself after the grid lands).
    else if (m.w === 'alert' && m.d && m.d.key === 'sim')
      html += homeSimCard(m.d, e.width);
    // [v2.2.1.12] the 💼 resumo + the 🔥 heatmap ride their own
    // scope-selectable renderers (the account select + the body —
    // the body wires itself after the grid lands).
    else if (m.w === 'alert' && m.d && m.d.key === 'port')
      html += homePortCard(m.d, e.width);
    else if (m.w === 'alert' && m.d && m.d.key === 'div_heat')
      html += homeHeatCard(m.d, e.width);
    // [v2.2.1.16] THE USER'S MACRO WIDGET — a key of the ⚠️ Avisos
    // family: the curated TR · juros · inflação reads in the
    // dedicated 2-col widget (3 indicators per row, the smaller
    // fonts) — NOT a mutation of the 📈 KPIs macro cards (those stay
    // individual, per the user's revert).
    else if (m.w === 'alert' && m.d && m.d.key === 'macro')
      html += homeMacroWidgetCard(m.d, e.width);
    else if (m.w === 'alert') html += homeAlertCard(m.d, e.width);
  });
  grid.innerHTML = html || '<div class="muted home-card-empty">Nenhum widget — gerencie pelo ⚙️.</div>';
  // [v2.2.1.16] THE FIT'S OWN SAVE — RETIRED WITH THE COMPOSITE (no
  // fit migration exists to save a marker for; the writeback + the
  // drag commit own every placement PUT that remains).
  // [v2.2.0.13] the 🧪 widget's own boot — the shell landed above;
  // the interactive body (rows + results) wires itself NOW (the
  // saved rows and the standing read restore with it).
  var _simCardData = null;
  layout.forEach(function(e) {
    if (e && e.id === 'alert:sim') {
      var m = byId[e.id];
      if (m) _simCardData = m.d;
    }
  });
  if (_simCardData && document.getElementById('home-sim-body'))
    homeSimRenderBody(_simCardData);
  // [v2.2.1.12] the 💼 resumo + 🔥 heatmap bodies boot the same way
  // (the shells landed above; the select + the grid/heatmap wire
  // themselves now).
  // [v2.2.1.13] openai 4 — THE PERSISTED-SCOPE RE-READ: a fresh Painel
  // payload always seeds the CONSOLIDATED ("all") body, but the two
  // scope vars persist across HTMX round-trips — returning to the
  // Painel with account:2 still selected would paint the consolidated
  // numbers under account:2's name. A scope ≠ 'all' at boot re-reads
  // its own numbers through the ONE scoped fetch (_hsScopeRead — the
  // same flight the select's change owns); 'all' paints the seed.
  var _portCardData = null, _heatCardData = null;
  layout.forEach(function(e) {
    var m = byId[e.id];
    if (!m) return;
    if (e.id === 'alert:port') _portCardData = m.d;
    if (e.id === 'alert:div_heat') _heatCardData = m.d;
  });
  if (_portCardData && document.getElementById('home-port-body')) {
    // [v2.2.1.14] openai 1 — NORMALIZE BEFORE THE BOOT FLIGHT: the
    // persisted scope checks itself against THIS payload's offered
    // set first, so a phantom scope never fetches its own numbers
    // under a select the render would then relabel — the boot either
    // re-reads a LIVE scope or paints the consolidated seed.
    // [v2.2.2.0] the normalization is STAR-ONLY now (the resumo's own
    // contract — the .18 boot called _hsNormScope without the flag, so
    // a persisted user-scope survived the boot and fetched under a
    // select that never offered it): a persisted ⭐ account re-reads,
    // anything else lands on the first ⭐ account.
    _homePortScope = _hsNormScope(_homePortScope,
                                   _portCardData.accounts || [],
                                   _portCardData.users || [], true);
    if (_homePortScope && _homePortScope !== 'all')
      _hsScopeRead(_portCardData, 'port');
    else homePortRenderBody(_portCardData);
  }
  if (_heatCardData && document.getElementById('home-heat-body')) {
    // [v2.2.1.14] openai 1 — the heatmap's own boot normalization (the
    // 💼 body's contract above — a phantom scope never re-fetches).
    // [v2.2.2.1] U-B — star-only too (the 🔥 joins the 💼 contract:
    // a persisted user-scope/unstarred pick lands on the FIRST ⭐
    // account — the select never offered the old full catalog).
    _homeHeatScope = _hsNormScope(_homeHeatScope,
                                   _heatCardData.accounts || [],
                                   _heatCardData.users || [], true);
    if (_homeHeatScope && _homeHeatScope !== 'all')
      _hsScopeRead(_heatCardData, 'heat');
    else homeHeatRenderBody(_heatCardData);
  }
  applyPainelLayout();
  syncHomeGrids();
}

