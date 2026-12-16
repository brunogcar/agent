// [v2.1.5] The 🪙 Proventos view's CLIENT filter state — the type pills
// (type_key) + the heatmap drill-down month ("AAAA-MM").
// [v2.2.2.5] THE SPINOFF-PREP MOVE (the review's ask): the state lived
// in 60-alerts-global.js while its ONLY consumer sits here — a
// plain-script global is ONE shared scope, so the move is inert; the
// state now lives next to the code that reads it.
var _provFilterState = { type: '', month: '' };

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
    // [v2.1.15.1] the deep link's SUBTAB lands here (readView ran
    // before st existed — see its own comment)
    _perfSub: (root.getAttribute('data-perfsub') || ''),
    // [v2.1.15.4] the 🔴 LIVE family's own sub-subtab (anual/mensal/
    // diario — the deep link arms it beside the perf sub)
    _liveSub: (root.getAttribute('data-livesub') || ''),
    // [v2.2.0.8] the proventos deep link's subtab
    _provSub: (root.getAttribute('data-provsub') || ''),
    fundRows: null,        // [v2.0.9] id → movement row (the edit modal)
    storeError: null,   // [v1.22] degraded-store banner (corrupt file)
    pendingNote: null,  // [v1.22] {text, until} — post-mutation warnings
    undoTimer: null,    // [v1.22.3] the undo toast's expiry timer
    // [v2.2.0.12] 🧪 THE SIMULATOR'S OWN MEMORY (the user's ask:
    // "make simular open on right side bar and store the operations
    // untill we push a new button clear, or delete the operation"):
    // the what-if rows now live in the boot's own state — they
    // survive the panel's close/re-open (and a view switch on the
    // account level), clearing ONLY by the 🧹 Limpar button or the
    // per-row ❌ (the old modal wiped them on every open).
    // [v2.2.1.1] THE ROWS LIVE PER-SCOPE NOW (the user's ask: "not
    // only the operations, but the calculations per account are saved
    // kept") — null until renderSimSection loads the current scope's
    // slot from the SHARED cartSimState store (the same store the
    // Painel's read-only widget displays; the rows still survive
    // reloads, cleared only by the 🧹/❌, and the schema fence rides
    // the store's own normalizer).
    simRows: null,
    // [v2.2.1.3] ⚙️ OBSERVADOS & CADASTRO — the section's own SUBTABS
    // (the user's ask: the four management items — ⭐ observados · 📇
    // cadastro · 🧱 colunas · 💾 backup — organized as sub-tabs
    // instead of one long scroll). assetsTab survives re-renders and
    // panel close/re-open; watchColsCfg caches the resolved
    // home.watch_columns (null until the first 🧱 open fetches them).
    assetsTab: 'watch',
    watchColsCfg: null,
  };
  // [v2.1.15.1] the deep link's SUBTAB (readView stashed it above —
  // st didn't exist yet at that point); applied now, stash cleared.
  // [v2.1.15.4] the LIVE sub-subtab rides the same pattern.
  if (st._perfSub) { st.perfTab = st._perfSub; st._perfSub = ''; }
  if (st._liveSub) { st.liveTab = st._liveSub; st._liveSub = ''; }
  // [v2.2.0.8] the proventos deep link's subtab (readView stashed it
  // on the root — the perf precedent)
  if (st._provSub) { st.provTab = st._provSub; st._provSub = ''; }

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
    // [v2.1.15] a dash-slug arms its SUBTAB (evolucao-diario → the
    // perf view with the Diário pane pre-selected). [v2.1.15.1]
    // FIX (the deep-link crash): readView runs INSIDE the st literal
    // — ``st`` is still undefined here, and the v2.1.15 direct write
    // threw "Cannot set properties of undefined (setting 'perfTab')"
    // on the /evolucao-diario landing, killing the WHOLE carteira
    // boot. The subtab rides the root's own attribute now; the boot
    // applies it right after st exists.
    // [v2.1.15.4] the 🔴 LIVE family: the sub-subtab (anual/mensal/
    // diario) rides the data-livesub attribute the same way.
    // [v2.1.15.7] the Curva/Atribuição subtabs join the URL contract:
    // evolucao-atribuicao arms attr; evolucao-curva is an explicit
    // alias of the Curva default (the bare evolucao).
    if (v === 'evolucao-curva') {
      root.setAttribute('data-perfsub', 'curva');
    } else if (v === 'evolucao-taxas') {
      root.setAttribute('data-perfsub', 'taxas');
    } else if (v === 'proventos-eventos') {
      // [v2.2.0.8] the Proventos subtabs reach the URL too (the
      // user's ask): the bare proventos (and the proventos-visao
      // alias) is the Visão geral default; these three arm the sub.
      root.setAttribute('data-provsub', 'eventos');
    } else if (v === 'proventos-previsao') {
      root.setAttribute('data-provsub', 'previsao');
    } else if (v === 'proventos-sustentabilidade') {
      root.setAttribute('data-provsub', 'sust');
    } else if (v === 'evolucao-atribuicao') {
      root.setAttribute('data-perfsub', 'attr');
    } else if (v === 'evolucao-diario') {
      root.setAttribute('data-perfsub', 'live');
      root.setAttribute('data-livesub', 'diario');
    } else if (v === 'evolucao-live') {
      root.setAttribute('data-perfsub', 'live');
    } else if (v === 'evolucao-live-anual') {
      root.setAttribute('data-perfsub', 'live');
      root.setAttribute('data-livesub', 'anual');
    } else if (v === 'evolucao-live-mensal') {
      root.setAttribute('data-perfsub', 'live');
      root.setAttribute('data-livesub', 'mensal');
    }
    return CART_VIEW_IDS[v] || 'positions';
  }

  var _carteiraSilent = false;  // popstate switches WITHOUT pushing

  function goto(kind, id) {
    st.level = kind === 'users' ? { kind: 'users' }
             : { kind: kind, id: id };
    // [v2.2.1.1] the simulator is the LEVEL's own read now (the
    // per-scope store): a live switch with the 🧪 panel open re-renders
    // the section so the rows + the saved result swap with the scope.
    if (window._sidePanel && window._sidePanel.open &&
        window._sidePanel.sec === 'sim' &&
        typeof window.__cartSimRender === 'function')
      window.__cartSimRender();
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
    // [v2.2.0.13] a LEVEL SWITCH invalidates the standing simulation
    // (the scope fence's client half — openai P2): the results box
    // belongs to the OLD scope, so it clears and the generation rises
    // (a late answer from the old scope can never repaint here).
    if (typeof window.__cartSimInvalidate === 'function')
      window.__cartSimInvalidate();
    var _simRes = $('cart-sim-results');
    if (_simRes) _simRes.innerHTML = '';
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
    // [v2.1.15] the dash form (evolucao-diario) joins the view segment
    var a = location.pathname.match(/^\/webui\/carteira\/conta\/([^/]+)(?:\/([a-z-]+))?$/i);
    var kind = m ? 'user' : a ? 'account' : 'users';
    var id = m ? m[1] : a ? a[1] : null;
    var vseg = (a && a[2]) || '';
    // [v2.1.15.4] the 🔴 LIVE family's dash forms arm the perf sub
    // (+ the LIVE sub-subtab); the legacy 'evolucao-diario' migrates
    // to the renamed tab (LIVE + the Diário pane).
    // [v2.1.15.7] THE SUBTAB FAMILY GROWS (the user's ask — Curva/
    // Atribuição reach the URL too) and ONE PARSE feeds both the state
    // arms and the SAME-LEVEL repaint decision below: wantPerf/wantLive
    // are what the popped URL says the perf family should be showing.
    var wantPerf = null, wantLive = null;
    if (vseg === 'evolucao' || vseg === 'evolucao-curva') wantPerf = 'curva';
    if (vseg === 'evolucao-atribuicao') wantPerf = 'attr';
    if (vseg === 'evolucao-taxas') wantPerf = 'taxas';
    if (vseg === 'evolucao-diario') { wantPerf = 'live'; wantLive = 'diario'; }
    if (vseg === 'evolucao-live') { wantPerf = 'live'; wantLive = 'diario'; }
    if (vseg === 'evolucao-live-anual') { wantPerf = 'live'; wantLive = 'anual'; }
    if (vseg === 'evolucao-live-mensal') { wantPerf = 'live'; wantLive = 'mensal'; }
    // [v2.2.0.8] the Proventos subtabs (visao = the bare proventos
    // default; the dash slugs arm the sub)
    var wantProv = null;
    if (!vseg || vseg === 'proventos' || vseg === 'proventos-visao') {
      if (vseg) wantProv = 'visao';
    }
    if (vseg === 'proventos-eventos') wantProv = 'eventos';
    if (vseg === 'proventos-previsao') wantProv = 'previsao';
    if (vseg === 'proventos-sustentabilidade') wantProv = 'sust';
    // the ON-SCREEN selection before the state arms — the repaint
    // decision below compares what the DOM shows vs what the popped
    // URL asks for.
    var prevPerf = st.perfTab || 'curva';
    var prevLive = st.liveTab || 'diario';
    if (wantPerf) st.perfTab = wantPerf;
    if (wantLive) st.liveTab = wantLive;
    var vid = (vseg && CART_VIEW_IDS[vseg]) || 'positions';
    var sameLevel = st.level.kind === kind &&
      (kind === 'users' || String(st.level.id) === String(id));
    if (sameLevel) {
      if (st.view !== vid) switchView(vid);
      // [v2.1.15.7] F1 (mistral) — THE SAME-LEVEL SUBTAB REPAINT: every
      // perf-family slug maps to the same 'perf' view id, so a Back
      // from …/evolucao-live-mensal to …/evolucao-live-anual used to
      // hit this early return with the DOM still showing Mensal while
      // the state said Anual (and the pill's own guard then swallowed
      // the next click). When the popped URL's perf family selection
      // differs from what was on screen, re-render the perf bar —
      // loadPerf() is idempotent and the server memo makes the
      // re-fetch cheap.
      else if (vid === 'perf' && wantPerf &&
               (prevPerf !== wantPerf ||
                (wantPerf === 'live' && wantLive &&
                 prevLive !== wantLive))) {
        loadPerf();
      }
      // [v2.2.0.8] the proventos twin — a Back/Forward between
      // …/proventos-eventos and …/proventos-previsao repaints the
      // sub-tab (the same repaint the perf family owns)
      else if (vid === 'proventos' && wantProv &&
               (st.provTab || 'visao') !== wantProv) {
        st.provTab = wantProv;
        loadProventos();
      }
      return;
    }
    _carteiraSilent = true;
    try {
      goto(kind, id);
      if (kind === 'account' && vid !== 'positions') st.view = vid;
      // [v2.2.0.8] the proventos subtab arms BEFORE the first render
      if (kind === 'account' && vid === 'proventos' && wantProv)
        st.provTab = wantProv;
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
      // [v2.2.0.10] the manage body now lives in the panel's ⭐
      // section — a data reload while that section is ON SCREEN
      // re-renders it (the old modal-open check).
      if (window._sidePanel && window._sidePanel.open &&
          window._sidePanel.sec === 'assets') renderManage();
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
      // [v2.2.0.12] ➕, not 🏦 (the user's ask: "everywhere else it is
      // ➕ Nova conta, change 🏦 to ➕ on top button" — the 🏦 emote
      // stays the ACCOUNT's own icon on cards/crumbs/headers).
      html += '<button class="cart-btn" data-act="account" ' +
              'title="Nova conta para este usuário">➕ Nova conta</button>';
    }
    // [v2.2.0.12] THE IMPORT TWIN LEFT THE HEADER (the user's ask:
    // "📊 Importar planilha remove from top button, as it will show
    // only on each individual carteira") — the button lives ONLY in
    // the account level's view bar now (each carteira's own toolbar,
    // beside the ➕ Transação it feeds); the modal that picked the
    // destination account itself is gone with it.
    if (st.level.kind === 'users') {
      html += '<button class="cart-btn primary" data-act="user" ' +
              'title="Criar um usuário">➕ Novo usuário</button>';
    }
    // [v2.2.0.12] ⚠️ ALERTAS — its own top-right door (the user's ask:
    // "🔔 Alertas de preço remove from inside the config and add to
    // carteira top right buttons, but clicking it will open on right
    // side bar") — the section moved out of 🔎 Observados & Cadastro
    // into its own panel rail tab (sp-sec-alerts). [v2.2.1.8] the emote
    // is ⚠️ (the user's consistency ask — the Painel widget + this
    // door + the rail tab all wear the same one).
    html += '<button class="cart-btn" data-act="alerts" ' +
            'title="⚠️ Alertas de preço — criar, ver o estado e remover">⚠️ Alertas de preço</button>';
    // [v2.2.0.12] 🧩 GERENCIAR GRID — the one-click door to the panel's
    // grids manager (the user's ask: "🧩 Gerenciar Grid to all"); the
    // manager lists every grid the CURRENT level owns (usuarios on
    // 👥, contas on 👤, the account views on 🏦).
    html += '<button class="cart-btn" data-act="grids" ' +
            'title="🧩 Gerenciar Grid — os cards desta página (mover, tamanho, ocultar)">🧩 Gerenciar Grid</button>';
    // [v2.2.0.10] THE ⚆ GERENCIAR RETIREMENT (the user's ask: "add a
    // new icon, a more detailed specific name, and add to the right
    // sidebar") — the old ⚆ modal now lives in the panel's 🔎
    // Observados & Cadastro section (base.html sp-sec-assets); the
    // button opens the drawer on it. The name says WHAT it manages:
    // the ⭐ observados, the 📇 cadastro e o 💾 backup.
    // [v2.2.0.11] the icon is 🔎 (the user's ask — the ⭐ stays the
    // Painel's own starred-accounts mark).
    // [v2.2.0.12] the 🔔 alertas LEFT this section (its own tab now).
    html += '<button class="cart-btn" data-act="manage" ' +
            'title="🔎 Observados (⭐), 📇 cadastro e 💾 backup da carteira">🔎 Observados &amp; Cadastro</button>';
    // [v2.2.0.12] 🔄 RECARREGAR RETIRED (the user's ask: "🔄 Recarregar
    // remove that button, as it does nothing on those buttons on top
    // right") — the header's own reload was a no-op on the users/user
    // levels (the data loads with the page; the real refresh is the
    // browser's own F5).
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
                  events: 'cart-events', insiders: 'cart-insiders' };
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
    if (v === 'insiders') loadInsiders();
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
      // [v2.2.1.3] THE ⭐ READ RIDES THE EMPTY STATE TOO (the user's
      // ask: "add the Tickers Observados below the grid" — a carteira
      // with no users yet still owns its watched tickers; the box
      // simply stays empty when nothing is watched).
      box.innerHTML = emptyGuide('no_users') +
        '<div id="cart-watch-box" class="cart-watch-below"></div>';
      loadCartWatch();
      return;
    }
    // [v2.2.1.3] 🔎 Tickers Observados BELOW THE GRID (the user's
    // ask — the same ⭐ table the Painel renders, under the users
    // wall; the account-level page keeps its own book-only read).
    box.innerHTML = PageGrids.kpis('carteira:usuarios',
      d.users.map(function(u) {
        // [v2.2.0.12] L · 3 cols (the user's ask: "make the users and
        // carteiras cards default L · 3 cols currently M · 2 cols") —
        // one user card per row reads the whole stat strip without
        // the mid-card squeeze.
        return { id: 'user-' + u.id, label: u.name,
                 html: userCard(u),
                 width: 'large', height: 3 };   // L · 3 cols
      })) +
      '<div id="cart-watch-box" class="cart-watch-below"></div>';
    loadCartWatch();
  }

  // [v2.2.0.8] the user's ask (the KPI row's own twin of
  // statCellSigned) — the Lucro KPIs wear the SIGN's own color:
  // green when positive (NO plus sign — the number reads as-is),
  // red when negative; the tone rides PageGrids' cardHtml tone span.
  function signedKpi(label, val, tip) {
    var s = String(val == null ? '' : val).trim();
    var k = { label: label,
              value: s ? s.replace(/^\+/, '') : s, tooltip: tip };
    if (!s || s === '—') return k;
    var neg = s.charAt(0) === '-' || s.charAt(0) === '−' ||
              s.charAt(1) === '-' || s.charAt(1) === '−';
    k.tone = neg ? 'neg' : 'pos';
    return k;
  }

  function statCell(label, val, tooltip) {
    var v = (val === null || val === undefined || val === '')
      ? '<span class="muted">—</span>' : valNumHtml(val);
    return '<div class="cart-stat"' + (tooltip ? ' title="' + esc(tooltip) + '"' : '') + '>' +
      '<span class="cart-stat-l">' + esc(label) + '</span>' +
      '<span class="cart-stat-v">' + v + '</span></div>';
  }

  // [v2.2.0.7] the user's ask — Lucro não realizado wears the SIGN's
  // own color on the user/account cards: green when positive (NO plus
  // sign — the number reads as-is), red when negative.
  function statCellSigned(label, val, tooltip) {
    // [v2.2.0.7] the plus sign is STRIPPED (the user: "doesnt need +
    // sign") — the color alone carries the side; the minus stays.
    var s = String(val == null ? '' : val).trim();
    var shown = s.replace(/^\+/, '');
    var cell = statCell(label, shown || s, tooltip);
    if (!s || s === '—') return cell;
    var neg = s.charAt(0) === '-' || s.charAt(0) === '−' ||
              s.charAt(1) === '-' || s.charAt(1) === '−';
    return cell.replace('<span class="cart-stat-v">',
      '<span class="cart-stat-v ' + (neg ? 'val-neg' : 'val-pos') + '">');
  }

  function userCard(u) {
    // [v2.2.1.16] THE USER'S ASK — the usuario+carteira cards on
    // /webui/carteira e /webui/carteira/usuario carry the FIVE
    // result/caixa reads (📈 dia · 🗓️ mês · 📅 ano · 🎯 total ·
    // 💰 caixa) beside the classic trio, and the trio gains its icons
    // (💼 patrimônio · 📊 lucro não realizado · 📐 lucro %) — the
    // same honest reads the 💼 resumo widget owns (the scope-locked
    // resumo_report walk, its completeness notes as tooltips).
    var _rs = u.resumo_items || [];
    var _byCode = {};
    _rs.forEach(function(it) { _byCode[it.code] = it; });
    var _stat = function(code, label, tip) {
      var it = _byCode[code];
      if (!it) return '';
      var v = (it.value_br == null || it.value_br === '') ? null : it.value_br;
      var cell = statCell((it.flag || '') + ' ' + (it.code || label),
                          v, (it.due_br || '') + (tip ? ' · ' + tip : ''));
      if (!v) return cell;
      var neg = String(v).charAt(0) === '-' || String(v).charAt(0) === '−';
      return cell.replace('<span class="cart-stat-v">',
        '<span class="cart-stat-v ' + (neg ? 'val-neg' : 'val-pos') + '">');
    };
    return '<div class="cart-ucard" data-user="' + esc(u.id) + '" role="button" tabindex="0">' +
      '<div class="cart-ucard-head">' +
        '<span class="cart-ucard-name" title="' + esc(u.name) + '">👤 ' + esc(u.name) + '</span>' +
        '<span class="cart-actions">' +
          '<button class="cart-icon-btn" data-eu="' + esc(u.id) + '" title="✏️ Editar usuário">✏️</button>' +
          '<button class="cart-icon-btn" data-du="' + esc(u.id) +
            '" title="🗑️ Excluir usuário (contas e transações junto)">🗑️</button>' +
        '</span></div>' +
      '<div class="cart-ucard-stats">' +
        statCell('💼 Patrimônio', u.value, 'Soma das contas deste usuário ao último pregão com cotação') +
        statCellSigned('📊 Lucro não realizado', u.profit, 'Patrimônio − custo das posições abertas') +
        statCell('📐 Lucro %', u.profit_pct, 'Lucro sobre o custo (PM)') +
        _stat('Resultado (dia)', null, null) +
        _stat('Resultado (mês)', null, null) +
        _stat('Resultado (ano)', null, null) +
        _stat('Resultado (total)', null, null) +
        _stat('Caixa disponível', null, null) +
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
      { label: '💼 Patrimônio', value: u.value,
        tooltip: 'Soma das contas deste usuário ao último pregão com cotação' },
      { label: 'Custo (PM)', value: u.cost,
        tooltip: 'Total original — quantidade × preço médio (taxas incluídas)' },
      // [v2.2.0.8] the user's ask — Lucro não realizado/Lucro realizado
      // wear the sign's color: green positive (NO plus), red negative
      signedKpi('📊 Lucro não realizado', u.profit,
        'Patrimônio − custo das posições abertas'),
      { label: '📐 Lucro %', value: u.profit_pct,
        tooltip: 'Lucro não realizado sobre o custo' },
      signedKpi('Lucro realizado', u.realized,
        'Vendas já efetuadas: (preço de venda − PM) × quantidade − taxas'),
    ];
    // [v2.2.1.16] THE USER'S ASK — the five result/caixa reads join the
    // user page's own KPI row (📈 dia · 🗓️ mês · 📅 ano · 🎯 total ·
    // 💰 caixa), each read the resumo walk's own honest completeness
    // note as its tooltip; the trio above gains its icons (💼 · 📊 ·
    // 📐). Fail-open: no resumo_items → the classic five stand alone.
    (u.resumo_items || []).forEach(function(it) {
      if (!it || !it.code) return;
      var k = signedKpi((it.flag || '') + ' ' + it.code,
                       it.value_br, it.due_br || '');
      kpis.push(k);
    });
    var html = kpiCardsHtml('carteira:usuario', kpis);
    // the subtab bar — Contas (the default) · IR (the v1.22.2
    // collapsible's own content, lazily fetched on first open exactly
    // as the <details> did — the walk replays the user's whole history).
    var tab = st.userTab || 'accounts';
    var tabs = [
      { key: 'accounts', label: '🏦 Contas',
        title: 'As contas do usuário — posições e transações por conta' },
      // [v2.2.0] 💰 Caixa — the user-level cash surface (the roadmap
      // item): the consolidated ledger + the 90-day projection with
      // EVERY account's lane in the same combo — "how does MY whole
      // cash project" without clicking account to account (the
      // /funds + /projection payloads were already scope-aware; the
      // surface is what was missing).
      { key: 'caixa', label: '💰 Caixa',
        title: 'O caixa consolidado do usuário — movimentações, KPIs e a projeção 90 dias com a lane de CADA conta' },
      { key: 'ir', label: '🧾 IR',
        title: 'Imposto de renda mês a mês (swing × day trade, estimativa) — DARFs, pagamentos e a memória de cálculo' }
    ];
    // [v2.2.1.6] the subtab bar wears the header's own box too (the
    // user's ask — the same chrome the conta view bar + the 💼 Carteira
    // header ride; one surfaced bar per level).
    html += '<div class="subtab-nav cart-subtab-boxed" role="tablist">' + tabs.map(function(t) {
      return '<button type="button" role="tab" class="subtab-btn' +
        (t.key === tab ? ' active' : '') +
        '" data-usertab="' + esc(t.key) + '" aria-selected="' +
        (t.key === tab) + '" title="' + esc(t.title) + '">' +
        esc(t.label) + '</button>';
    }).join('') + '</div>';
    if (tab === 'caixa') {
      // the user-level Caixa pane — loadCaixa renders into it with
      // the consolidated read (the account column joins the
      // movimentações table at this scope).
      html += '<div id="cart-user-caixa">' +
        '<span class="loading">⏳ Calculando o caixa…</span></div>';
    } else if (tab === 'ir') {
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
        html += PageGrids.kpis('carteira:contas',
          u.accounts.map(function(a) {
            // [v2.2.0.12] L · 3 cols (the users wall's own change —
            // "make the users and carteiras cards default L · 3
            // cols").
            return { id: 'acc-' + a.id,
                     label: a.name, html: accountCard(a),
                     width: 'large', height: 3 };  // L · 3 cols
          }));
      }
    }
    // [v2.2.1.3] 🔎 Tickers Observados BELOW THE GRID (the user's ask —
    // the same ⭐ table the Painel renders, under the accounts grid;
    // it rides the Contas/IR subtabs of the user page — the watchlist
    // is a page-level read, not a tab's content; the account-level page
    // keeps its own book-only read).
    // [v2.2.1.16] THE USER'S ASK — the 💰 Caixa subtab DROPS the ⭐
    // box ("no need to have 🔎 Tickers Observados here"): a cash view
    // is a cash view — the observados read stays where the positions
    // live (Contas · IR) and on the users wall, never under the caixa.
    if (tab !== 'caixa') {
      html += '<div id="cart-watch-box" class="cart-watch-below"></div>';
    }
    box.innerHTML = html;
    if (tab !== 'caixa') loadCartWatch();
    if (tab === 'ir') loadIR();
    if (tab === 'caixa') loadCaixa('cart-user-caixa');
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
          // [v2.2.0] qwen's review — THE TWO-STEP CONFIRM's payload:
          // the toggle's own data carries the codes + values it marks
          // paid ("6015 R$ 123,45 · 6120 R$ 0,00 · vence 31/01/2026"),
          // so the confirm dialog names what a mis-click would sign.
          var darfsSum = (m.darfs || []).map(function(d) {
            return d.code + ' R$ ' + d.value_br;
          }).join(' · ') + ' · vence ' +
            esc((m.due_date || '').split('-').reverse().join('/'));
          paidBtn = (m.darf_paid
            ? '<button class="cart-icon-btn ir-paid-btn is-on" data-ir-paid="' +
                valEsc(u.user_id + '|' + m.month) +
                '" data-ir-unpay="1" title="✓ Mês marcado como pago — clique para DESMARCAR">✓ pago</button>'
            : '<button class="cart-icon-btn ir-paid-btn" data-ir-paid="' +
                valEsc(u.user_id + '|' + m.month) + '" data-ir-sum="' +
                valEsc(darfsSum) +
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
        // [v2.2.0] qwen's v2.1.13.1 review — THE TWO-STEP CONFIRM:
        // marking a tax month PAID names the DARFs (código + valor) and
        // the vencimento before the POST — a tax-compliance toggle is
        // where a mis-click costs the most (the ⚠️ card goes quiet on a
        // month you never paid). Unmarking stays one click: undoing is
        // safe, asserting is the risky direction.
        if (!unpay) {
          var _sum = btn.getAttribute('data-ir-sum') || '';
          var _ok = window.confirm(
            'Marcar este mês como PAGO no registro do app?\n\n' +
            (_sum ? _sum + '\n\n' : '') +
            'O card ⚠️ DARFs do Painel sai do alerta para este mês ' +
            '(o recibo fica com você).');
          if (!_ok) return;
        }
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
    // [v2.2.1.16] THE USER'S ASK — the account cards join the five
    // result/caixa reads with their icons (the trio's icons too:
    // 💼 · 📊 · 📐), each read its own honest completeness note as the
    // tooltip (the scope-locked resumo walk, fail-open when the
    // payload doesn't carry the reads yet).
    var _rs = a.resumo_items || [];
    var _byCode = {};
    _rs.forEach(function(it) { _byCode[it.code] = it; });
    var _stat = function(code) {
      var it = _byCode[code];
      if (!it) return '';
      var v = (it.value_br == null || it.value_br === '') ? null : it.value_br;
      var cell = statCell((it.flag || '') + ' ' + (it.code || ''),
                          v, it.due_br || '');
      if (!v) return cell;
      var neg = String(v).charAt(0) === '-' || String(v).charAt(0) === '−';
      return cell.replace('<span class="cart-stat-v">',
        '<span class="cart-stat-v ' + (neg ? 'val-neg' : 'val-pos') + '">');
    };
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
        statCell('💼 Patrimônio', a.value, 'Posições desta conta ao último pregão com cotação') +
        statCellSigned('📊 Lucro não realizado', a.profit, 'Patrimônio − custo das posições abertas') +
        statCell('📐 Lucro %', a.profit_pct, 'Lucro sobre o custo (PM)') +
        _stat('Resultado (dia)') +
        _stat('Resultado (mês)') +
        _stat('Resultado (ano)') +
        _stat('Resultado (total)') +
        _stat('Caixa disponível') +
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

    var html = '';
    // [v1.22.3] Alertas disparados — the banner between the KPIs and
    // the view bar (loaded async; hidden when empty).
    html += '<div id="cart-alert-banner"></div>';
    // [v1.22.3] FIVE views now: Posições · Transações · Proventos ·
    // Evolução · Alocação — each lazy (loaded on first open).
    // [v2.0.9] TWO more: 💰 Caixa (aportes/retiradas CRUD + the saldo)
    // and 📅 Agenda (the upcoming ex/payment calendar).
    // [v2.2.1.8] THE BOX RETIRED + THE SCOPE LABEL GONE (the user's
    // asks: the conta view bar "doesnt need to have background like
    // header" and the "Bruno · 307483-8 · XP · pregão …" line need not
    // display) — the pills + action buttons ride a plain bar now (the
    // v2.2.1.6 boxed chrome was the ask THEN; the consistency pass
    // now reads the bar as a floating toolbar again).
    html += '<div class="cart-viewbar"><div class="cart-pills" role="group" aria-label="Visão">' +
      '<button class="cart-pill' + (st.view === 'positions' ? ' is-active' : '') +
        '" data-view="positions">📌 Posições</button>' +
      '<button class="cart-pill' + (st.view === 'txs' ? ' is-active' : '') +
        '" data-view="txs">🔄 Transações</button>' +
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
        '" data-view="alloc">🥧 Alocação</button>' +
      // [v2.2.2.2] 🕵️ INSIDERS — the user's ask: the insiders actions
      // (weekly compra ∥ venda clusters) for the companies THIS
      // carteira holds, chronological, each row linking to the
      // company's Insiders page.
      '<button class="cart-pill' + (st.view === 'insiders' ? ' is-active' : '') +
        '" data-view="insiders" title="Clusters de compra/venda de insiders nos papéis mantidos">🕵️ Insiders</button></div>' +
      '<span class="cart-toolbar-spacer"></span>' +
      '<button class="cart-btn" data-act="sim" ' +
        'title="Simular vendas/compras sem gravar nada">🧪 Simular</button>' +
      '<button class="cart-btn" data-act="fund" ' +
        'title="Registrar aporte ou retirada de caixa nesta conta">➕ Movimentação</button>' +
      // [v2.2.0.9] the user's ask — ➕ Transação wears the same neutral
      // skin as its siblings (no primary class anymore).
      '<button class="cart-btn" data-act="tx" ' +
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
    // [v2.2.2.2] the 🕵️ Insiders pane (the lazy-view pattern — the
    // loader renders the scope's held tickers' cluster rows).
    html += '<div id="cart-insiders" class="cart-view"' +
      (st.view === 'insiders' ? '' : ' hidden') + '></div>';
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
    // [v2.2.2.6] THE MISSING BOOT LOADER: every deep-linked view rides
    // this list EXCEPT insiders — the v2.2.2.2 view never joined it, so
    // a direct /conta/{id}/insiders landing (or any reload on that
    // URL) rendered an EMPTY pane until the user clicked the pill by
    // hand (switchView owns the loaders; the boot's own first render
    // never ran one for this view — live-verified: the pane's HTML
    // stayed "" with zero insiders API calls on the deep link).
    if (st.view === 'insiders') loadInsiders();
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
      // [v2.1.15] THE LIVE MARKER — the quote reads the LIVE chain
      // (Yahoo intraday over the synced cotahist): 🟢 ao vivo with the
      // as-of time (the ⭐ live-quote vocabulary).
      var liveFlag = r.live_quote
        ? ' ' + flagHtml('🟢', 'Cotação ao vivo' +
            (r.live_as_of ? ' — atualizada ' + esc(String(r.live_as_of)) : '') +
            ' (Yahoo, intradiária) — o fechamento do cotahist fica por baixo.')
        : '';
      // [v1.28.3] The Valor Hoje (the row's MAIN price) wears
      // the band pill; PM (a cost basis, not a market price) stays
      // plain — "just apply to main price".
      var priceCell = (r.price_pill
        ? homePricePill(r.price_pill, r.price)
        : valNumHtml(r.price)) + liveFlag + staleFlag;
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

  function kpiCardsHtml(key, kpis) {
    // [v2.2.0.6] every carteira KPI row rides its OWN PageGrids view —
    // the drag/resize/hide grammar + the 🔧 Gerenciar Grid manager.
    return PageGrids.kpis(key, kpis || []);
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
    // [v2.2.0.3] openai F8 — kill the income-mix chart BEFORE the
    // pane is replaced: the old instance stayed registered against
    // its detached canvas (a failed or empty next response left it
    // alive forever — Chart.js keeps animating a canvas nobody
    // sees, and the next mix chart stacked on top).
    if (st.mixChart) {
      try { st.mixChart.destroy(); } catch (e) {}
      st.mixChart = null;
    }
    // [v2.2.0.8] the por ativo donut's twin
    if (st.tkChart) {
      try { st.tkChart.destroy(); } catch (e) {}
      st.tkChart = null;
    }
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

  // [v2.2.2.4] U2/U3 — THE PROVENTOS-MIX COLOR VOCABULARY + THE ONE
  // DOUGHNUT BUILDER (the chart refactor): the palette was born
  // TWICE in this closure (the legend's copy and the chart's private
  // twin — the same six hexes maintained in two places, one round
  // apart) and the two 🍩 donuts (renda por tipo · renda por ativo)
  // each hand-rolled its own Chart.js construction. ONE vocabulary +
  // ONE builder serve both charts now — the legend dots, the type
  // slices and the tooltip reads all read the same map.
  var MIX_COLORS = { div: '#F9CEA2', jcp: '#ECA6A6', rest: '#FFD96B',
                     rend: '#DCB1C4', atm: '#BFB3DA', outros: '#CCD5E1' };
  var MIX_NAMES = { div: 'Dividendos', jcp: 'JCP', rest: 'Restituição',
                    rend: 'Rendimento', atm: 'At. monetária',
                    outros: 'Outros' };
  function buildMixDoughnut(canvas, keys, values, colors, read) {
    // ONE doughnut: cutout 62%, no legend, the slice's own tooltip read
    // (the "11,8% (R$ 590,56)" contract — `read(item)` returns the
    // string, `item.dataIndex` is Chart.js 4's slice key), animation
    // off, fixed size (the mounted twins' own shape; Chart.js never
    // reflows it).
    return new Chart(canvas.getContext('2d'), {
      type: 'doughnut',
      data: {
        labels: keys,
        datasets: [{
          data: values,
          backgroundColor: colors,
          borderWidth: 1,
        }],
      },
      options: {
        cutout: '62%',
        plugins: {
          legend: { display: false },
          tooltip: { enabled: true, callbacks: { label: read } },
        },
        animation: false,
        responsive: false,
      },
    });
  }

  function renderProventos(j) {
    var box = $('cart-proventos');
    if (!box) return;
    if (j._error) {
      // [v2.2.0.3] openai F8 — the error path replaces the pane too:
      // the mix chart must not outlive its canvas.
      if (st.mixChart) {
        try { st.mixChart.destroy(); } catch (e) {}
        st.mixChart = null;
      }
      if (st.tkChart) {
        try { st.tkChart.destroy(); } catch (e) {}
        st.tkChart = null;
      }
      box.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
      return;
    }
    if (j.empty) {
      // [v2.2.0.3] openai F8 — same for the empty pane.
      if (st.mixChart) {
        try { st.mixChart.destroy(); } catch (e) {}
        st.mixChart = null;
      }
      if (st.tkChart) {
        try { st.tkChart.destroy(); } catch (e) {}
        st.tkChart = null;
      }
      box.innerHTML = '<div class="cart-empty"><h3>💡 Sem dados ainda</h3>' +
        '<p>Registre transações para ver os proventos recebidos por posição.</p></div>';
      return;
    }
    // [v2.1.5] THE SUB-TAB BAR — [v2.2.0.8] THE RESTRUCTURE (the
    // user's ask): the new FIRST tab 📊 Visão geral owns the KPI row,
    // the two Meta bars (mensal + anual), the TWO donuts (por tipo +
    // por ativo) and the 🪙 Por ativo table; 📋 Eventos recebidos
    // keeps only the heatmap + the events table; 🔮 Previsão and 🌱
    // Sustentabilidade stand as they were. The active sub-tab rides
    // st.provTab; a switch re-runs loadProventos (the same lazy-refetch
    // cadence every view pill uses) AND pushes its own URL
    // (/proventos, /proventos-eventos, /proventos-previsao,
    // /proventos-sustentabilidade — the deep links arm st.provTab
    // before the first render; the user's "assign URLs to the tabs").
    st.provLast = j;
    var tab = st.provTab || 'visao';
    var pill = function(key, label, tip) {
      return '<button class="cart-pill' + (tab === key ? ' is-active' : '') +
        '" data-provtab="' + key + '" title="' + esc(tip) + '">' + label + '</button>';
    };
    box.innerHTML =
      '<div class="cart-viewbar cart-subviewbar"><div class="cart-pills" role="group" aria-label="Proventos">' +
      pill('visao', '📊 Visão geral',
        'O resumo: KPIs, as metas de renda passiva (mensal e anual), a renda por tipo e por ativo') +
      pill('eventos', '📋 Eventos recebidos',
        'O que já caiu: o mapa ano × mês e cada evento recebido') +
      pill('previsao', '🔮 Previsão',
        'O calendário de recebimentos — janelas de 30/60/90 dias, garantido vs estimado') +
      pill('sust', '🌱 Sustentabilidade',
        'Payout × lucro × FCO de cada ativo em carteira — quem distribui dentro do que ganha') +
      '</div></div>' +
      '<div id="cart-prov-visao" class="cart-view"' +
        (tab === 'visao' ? '' : ' hidden') + '></div>' +
      '<div id="cart-prov-eventos" class="cart-view"' +
        (tab === 'eventos' ? '' : ' hidden') + '></div>' +
      '<div id="cart-prov-previsao" class="cart-view"' +
        (tab === 'previsao' ? '' : ' hidden') + '></div>' +
      '<div id="cart-prov-sust" class="cart-view"' +
        (tab === 'sust' ? '' : ' hidden') + '></div>';
    box.querySelectorAll('[data-provtab]').forEach(function(b) {
      b.addEventListener('click', function() {
        if (b.getAttribute('data-provtab') === (st.provTab || 'visao')) return;
        st.provTab = b.getAttribute('data-provtab');
        pushProvUrl();
        loadProventos();
      });
    });
    renderProvVisao(j);
    renderProvEventos(j);
    if (tab === 'previsao') loadProvPrevisao();
    if (tab === 'sust') loadProvSust();
  }

  // [v2.2.0.8] THE PROVENTOS SUBTAB'S OWN URL — the same deep-link
  // contract the conta views + the evolucao subtabs own: the pill
  // pushes, the back/forward walk repops.
  var PROV_SUB_SLUGS = { visao: 'proventos', eventos: 'proventos-eventos',
                          previsao: 'proventos-previsao',
                          sust: 'proventos-sustentabilidade' };
  function pushProvUrl() {
    if (st.level.kind !== 'account') return;
    var s = PROV_SUB_SLUGS[st.provTab || 'visao'] || 'proventos';
    var url = levelUrl(st.level) + '/' + s;
    if (location.pathname === url) return;
    try {
      history.pushState({ webuiNav: 'self' }, '', url + location.search);
    } catch (err) { /* noop */ }
  }

  // [v2.2.0.8] THE VISÃO GERAL PANE — the restructure's new first
  // read: the KPI row, the 🎯 Meta mensal + the new 🎯 Meta anual
  // bars, the TWO named donuts (renda por tipo + renda por ativo,
  // side by side) and the 🪙 Por ativo table.
  function renderProvVisao(j) {
    var pane = $('cart-prov-visao');
    if (!pane) return;
    var html = kpiCardsHtml('carteira:proventos', j.kpis);
    // ── 🎯 Meta mensal + 🎯 Meta anual (the two progress bars) ──
    // [v2.2.0.2] the goal is PER-SCOPE (portfolio.income_goal_map,
    // the ✏️ writes THIS scope's key); [v2.2.0.8] the bar pair —
    // MENSAL (the 12m monthly average vs the monthly goal) + ANUAL
    // (the YTD vs its OWN goal, portfolio.income_goal_year_map), the
    // user: "another goal value".
    if (j.income_goal) {
      var ig = j.income_goal;
      var hasGoal = ig.goal > 0;
      var pctFill = Math.max(0, Math.min(100, ig.pct || 0));
      // [v2.2.0.13] the threshold palette retired in [v2.2.1.0] —
      // THE GRADIENT JOURNEY (the user's ask: "instead of the 1/3
      // hardcoded with set colors i want it now to be gradient —
      // starting from 0 red, until 50% percentil yellow, then at
      // 100 green, as it progresses, color changes and mixes with
      // gradiant"): the fill's leading edge reads the CONTINUOUS
      // interpolation (red → yellow over 0–50%, yellow → green over
      // 50–100%) and the fill itself paints the journey up to there
      // (a horizontal gradient from red to the current color — at
      // 100% the whole red→yellow→green walk shows).
      var _goalHue = function(t) {
        function mix(a, b, f) {
          return [Math.round(a[0] + (b[0] - a[0]) * f),
                  Math.round(a[1] + (b[1] - a[1]) * f),
                  Math.round(a[2] + (b[2] - a[2]) * f)];
        }
        var RED = [239, 68, 68], YEL = [234, 179, 8], GRN = [34, 197, 94];
        var c = t <= 0.5 ? mix(RED, YEL, t / 0.5)
                         : mix(YEL, GRN, (t - 0.5) / 0.5);
        return 'rgb(' + c[0] + ',' + c[1] + ',' + c[2] + ')';
      };
      // [v2.2.1.1] THE YELLOW MILESTONE SITS AT ITS OWN JOURNEY SPOT
      // (openai's finding: the old middle stop — hue(t * 0.85) at
      // max(12, t * 60)% — never placed pure yellow at 50% of the
      // walk; at 100% the yellow read at 60% as a yellow-green). The
      // journey maps onto the FILL's own width: red at 0, yellow at
      // the 50% milestone's relative position (50/t), the current
      // color at the leading edge — at 100% exactly the user's spec:
      // "starting from 0 red, until 50% percentil yellow, then at
      // 100 green, as it progresses, color changes and mixes".
      var goalGrad = function(pct) {
        if (pct == null) return '';
        var t = Math.max(0, Math.min(100, pct)) / 100;
        var stops = 'var(--color-danger, #ef4444) 0%';
        if (t > 0.5) {
          stops += ',#eab308 ' + Math.round(50 / t) + '%';
        }
        stops += ',' + _goalHue(t) + ' 100%';
        return ';background:linear-gradient(90deg,' + stops + ')';
      };
      // [v2.2.0.9] THE GOAL ROW (the user's ask: "make those progress
      // bars, side by side not one on top of the other") — the mensal
      // + the anual bars wrap in ONE .prov-goal-row grid (the CSS
      // twin), sharing the line on wide screens and stacking under
      // 900px; each bar's own title/read/✏️/bar markup is untouched.
      html += '<div class="prov-goal-row">';
      html += '<div class="prov-goal" title="A média mensal BRUTA dos ' +
        'últimos 12 meses (' + valEsc(ig.avg_br) + ') rumo à meta de ' +
        (hasGoal ? valEsc(ig.goal_br) + '/mês' : '— (não definida)') +
        ' — o ✏️ edita a meta DESTE escopo (conta ou usuário).">' +
        '<div class="prov-goal-head"><span>🎯 Meta mensal renda passiva</span>' +
        '<span class="prov-goal-read">' + valEsc(ig.avg_br) + ' de ' +
        (hasGoal ? valEsc(ig.goal_br) + '/mês · ' + valEsc(ig.pct_br)
                 : '—/mês') + '</span>' +
        '<button class="cart-icon-btn" data-goal-edit="1" ' +
          'title="Definir a meta mensal deste escopo (R$/mês)">✏️</button></div>' +
        '<div class="prov-goal-bar" role="progressbar" aria-valuemin="0" ' +
        'aria-valuemax="100" aria-valuenow="' + pctFill + '"' +
        ' aria-label="Progresso da meta mensal de renda passiva">' +
        '<div class="prov-goal-fill' + (ig.pct >= 100 ? ' is-done' : '') +
          '" style="width:' + pctFill + '%' + goalGrad(hasGoal ? (ig.pct || 0) : null) + '"></div></div>' +
        // [v2.2.0.10] THE PACE LINE RETIRED (the user's ask: remove the
        // text below the bar) — the bar's own head carries the read
        // (avg de goal/mês); the YTD pace stays on the ANUAL twin
        // where it belongs.
        '</div>';
      // the ANUAL twin — YTD vs its own goal
      var hasYear = (ig.goal_year || 0) > 0;
      var yFill = Math.max(0, Math.min(100, ig.ytd_pct || 0));
      html += '<div class="prov-goal" title="O recebido NESTE ano (YTD ' +
        valEsc(ig.ytd_br) + ') rumo à meta anual de ' +
        (hasYear ? valEsc(ig.goal_year_br) : '— (não definida)') +
        ' — o ✏️ edita a meta DESTE escopo.">' +
        '<div class="prov-goal-head"><span>🎯 Meta anual renda passiva</span>' +
        '<span class="prov-goal-read">' + valEsc(ig.ytd_br) + ' de ' +
        (hasYear ? valEsc(ig.goal_year_br) + ' · ' + valEsc(ig.ytd_pct_br)
                 : '—') + '</span>' +
        '<button class="cart-icon-btn" data-goal-edit-year="1" ' +
          'title="Definir a meta anual deste escopo (R$/ano)">✏️</button></div>' +
        '<div class="prov-goal-bar" role="progressbar" aria-valuemin="0" ' +
        'aria-valuemax="100" aria-valuenow="' + yFill + '"' +
        ' aria-label="Progresso da meta anual de renda passiva">' +
        '<div class="prov-goal-fill' + (ig.ytd_pct >= 100 ? ' is-done' : '') +
          '" style="width:' + yFill + '%' + goalGrad(hasYear ? (ig.ytd_pct || 0) : null) + '"></div></div>' +
        '</div>';
      // [v2.2.0.9] the .prov-goal-row close — both bars inside
      html += '</div>';
    }
    // ── the donut row: 🍩 Renda por tipo + 🍩 Renda por ativo ──
    // [v2.2.0.8] both donuts live side by side with their own names
    // (the user's ask: the chart AND the table get names), the type
    // donut moved from the old eventos pane, the por ativo donut is
    // NEW (income_mix.by_ticker).
    // [v2.2.2.4] U2/U3 — the palette + names ride the closure-level
    // ONE vocabulary (MIX_COLORS/MIX_NAMES above — the chart-refactor
    // round retired this function's private twin copy)
    if (j.income_mix && j.income_mix.by_type &&
        Object.keys(j.income_mix.by_type).length) {
      var im = j.income_mix;
      html += '<div class="prov-mix-row">';
      // 🍩 Renda por tipo (12m) — the name rides its own header
      var keys = Object.keys(im.by_type);
      html += '<div class="prov-mix" title="A composição da renda recebida ' +
        'nos últimos 12 meses por tipo — dos quais R$ ' +
        (im.rest_br ? valEsc(im.rest_br) : '0,00') +
        ' em restituição de capital (retorno DE capital, não renda).">' +
        '<div class="cart-sec-head prov-mix-title"><h3>🍩 Renda por tipo (12m)</h3></div>' +
        // [v2.2.0.9] THE LEGEND ON TOP (the user's ask: "make legend
        // with just the items on top, instead of list on the side") —
        // the legend renders BEFORE the chart wearing the -top twin.
        // [v2.2.0.11] THE READ IS BACK IN THE LEGEND (the user's report:
        // "data in the ring charts are 0% () while it should display
        // like 11,8% (R$ 590,56)") — the % + R$ reads ride the legend
        // item BESIDE the dot + name again (the hover tooltip keeps
        // its own read; the legend now carries it without hovering).
        // The pct read formats pt-BR (11,8) with the R$ from
        // by_type_br (brl2 — the R$ comes included).
        '<ul class="prov-mix-legend prov-mix-legend-top">' +
        keys.map(function(k) {
          // [v2.2.1.0] THE VALUES LEFT THE LEGEND (the user's ask: "no
          // need to put the values like 10% (R$ 6.724,14) on the
          // legent, just on the ring, as it already has") — the legend
          // carries the dot + name only; the % + R$ read rides the
          // ring's own slice tooltip.
          return '<li><span class="prov-mix-dot" style="background:' +
            MIX_COLORS[k] + '"></span>' + valEsc(MIX_NAMES[k] || k) + '</li>';
        }).join('') +
        (im.rest_br ? '<li class="prov-mix-rest">⚠️ dos quais R$ ' +
          valEsc(im.rest_br) + ' em restituição de capital — retorno ' +
          'DE capital, não renda.</li>' : '') +
        '</ul>' +
        '<div class="prov-mix-chart"><canvas id="prov-mix-chart" ' +
          'width="120" height="120" aria-label="Composição da renda por tipo"></canvas></div>' +
        '</div>';
      // 🍩 Renda por ativo (12m) — the por ativo donut
      if (im.by_ticker && Object.keys(im.by_ticker).length) {
        // [v2.2.0.9] THE PER-TICKER PALETTE (the user's ask: "the
        // tickers do not use color scheme, each have its color to
        // display on the ring chart") — the single-hue brand ramp
        // retired; each ticker wears its OWN _pieColors slot (the
        // ring palette the 🏭/🎯 alocação donuts ride — same
        // initCarteiraPage closure, declared ~line 20271), and the
        // legend dot wears the SAME inline color as its slice.
        var tkPal = _pieColors(Object.keys(im.by_ticker).length);
        html += '<div class="prov-mix" title="A renda recebida nos ' +
          'últimos 12 meses por ativo — quem pagou o quê.">' +
          '<div class="cart-sec-head prov-mix-title"><h3>🍩 Renda por ativo (12m)</h3></div>' +
          // [v2.2.0.11] the read twin — each legend item carries its
          // own "11,8% (R$ 590,56)" beside the dot + ticker (the
          // user's report; the tooltip keeps its hover read).
          '<ul class="prov-mix-legend prov-mix-legend-top">' +
          Object.keys(im.by_ticker).map(function(tk, i) {
            // [v2.2.1.0] the read twin left the legend too (the ring's
            // slice tooltip owns the "11,8% (R$ 590,56)" read).
            return '<li><span class="prov-mix-dot" style="background:' +
              tkPal[i] + '"></span>' + tkPillHtml(tk) + '</li>';
          }).join('') + '</ul>' +
          '<div class="prov-mix-chart"><canvas id="prov-tk-chart" ' +
            'width="120" height="120" aria-label="Renda por ativo"></canvas></div>' +
          '</div>';
      }
      html += '</div>';
    }
    // ── 🪙 Por ativo (the table, moved from the old eventos pane) ──
    if ((j.by_ticker || []).length) {
      html += '<div class="cart-sec-head"><h3>🪙 Por ativo</h3></div>' +
        '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Ticker</th><th>Nome</th><th class="th-num">Eventos</th>' +
        '<th class="th-num">Qtd atual</th><th class="th-num">PM</th>' +
        '<th class="th-num">Recebido</th><th class="th-num">A receber</th>' +
        '<th class="th-num" title="Yield sobre o custo — total recebido ÷ custo atual">YOC</th>' +
        '<th class="th-num" title="Dividend yield 12m — recebido nos últimos 12 meses ÷ preço atual">DY 12m</th>' +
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
    pane.innerHTML = html;
    // [v2.2.0.2] THE GOAL'S OWN ✏️ (mensal) — writes THIS scope's key
    // in portfolio.income_goal_map, then refetches so both bars
    // repaint from the store. [v2.2.0.8] the ANUAL ✏️ twin writes
    // income_goal_year_map.
    function goalPrompt(kind) {
      var ig2 = (j.income_goal || {});
      var year = kind === 'year';
      var cur = year
        ? (ig2.goal_year > 0 ? String(ig2.goal_year).replace('.', ',') : '')
        : (ig2.goal > 0 ? String(ig2.goal).replace('.', ',') : '');
      var v = window.prompt(year
        ? 'Meta ANUAL de renda passiva deste escopo (R$/ano)' +
          ' — o ✏️ deixa vazio para apagar:'
        : 'Meta mensal de renda passiva deste escopo (R$/mês)' +
          ' — o ✏️ deixa vazio para apagar:', cur);
      if (v === null) return null;          // cancelled
      return parseFloat(String(v).replace(/\./g, '').replace(',', '.')
        .replace(/[^0-9.-]/g, ''));
    }
    // [v2.2.0.9] G7 (the LLM review) — the save's OWN honesty. The
    // old flow checked ONLY res.errors[mapKey], but the settings PUT
    // can refuse with a GENERIC errors._ key (the latched-store
    // block: "arquivo de configurações ilegível") or a plain non-200,
    // and both fell through as success — the silent loadProventos()
    // repaint put the OLD goal back on the bars and the save looked
    // like it worked. Now: BOTH fetches check r.ok, the save fails
    // whenever ok !== true OR res.errors is a non-empty object
    // (whatever the key), a failure ALERTS the first error message
    // (no silent refetch), and only a true success refreshes.
    function saveGoalMap(mapKey, num, scopeKey) {
      fetch('/api/webui/settings?_t=' + Date.now())
        .then(function(r) {
          if (!r.ok) throw new Error('HTTP ' + r.status);
          return r.json();
        })
        .then(function(sj) {
          var map = sj && sj.values && sj.values[mapKey];
          map = (map && typeof map === 'object')
            ? JSON.parse(JSON.stringify(map)) : {};
          if (isNaN(num) || num <= 0) delete map[scopeKey];
          else map[scopeKey] = num;
          var put = {};
          put[mapKey] = map;
          return fetch('/api/webui/settings', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(put)
          });
        })
        .then(function(r) {
          if (!r.ok) throw new Error('HTTP ' + r.status);
          return r.json();
        })
        .then(function(res) {
          if (!res || res.ok !== true ||
              (res.errors && Object.keys(res.errors).length)) {
            var msg = (res && res.errors)
              ? (Object.keys(res.errors).map(function(ek) {
                  return res.errors[ek];
                })[0] || 'erro desconhecido')
              : 'erro desconhecido';
            alert('Erro ao salvar a meta: ' + msg);
            return;
          }
          loadProventos();
        })
        .catch(function(err) {
          // [v2.2.0.9] no more silent refetch on a failed save — the
          // user hears what broke (network, non-JSON body, HTTP …).
          alert('Erro ao salvar a meta: ' +
            (err && err.message ? err.message : 'falha de rede.'));
        });
    }
    var goalBtn = pane.querySelector('[data-goal-edit]');
    if (goalBtn) goalBtn.addEventListener('click', function() {
      var ig2 = (j.income_goal || {});
      var num = goalPrompt('month');
      if (num === null) return;
      saveGoalMap('portfolio.income_goal_map', num, ig2.scope || 'all');
    });
    var goalYearBtn = pane.querySelector('[data-goal-edit-year]');
    if (goalYearBtn) goalYearBtn.addEventListener('click', function() {
      var ig2 = (j.income_goal || {});
      var num = goalPrompt('year');
      if (num === null) return;
      saveGoalMap('portfolio.income_goal_year_map', num, ig2.scope || 'all');
    });
    // [v2.2.0.2] mount the income-mix doughnut + [v2.2.0.8] the por
    // ativo doughnut (the canvases only exist when they rendered)
    // [v2.2.2.4] U3 — THE CHART REFACTOR: both 🍩 ride the ONE
    // buildMixDoughnut builder + the ONE palette vocabulary above
    // (the two hand-rolled constructions — same cutout, same plugins,
    // same destroy guard — were a copy apart)
    var mixCv = pane.querySelector('#prov-mix-chart');
    if (mixCv && typeof Chart !== 'undefined' && j.income_mix) {
      var im2 = j.income_mix;
      var keys2 = Object.keys(im2.by_type || {});
      if (keys2.length) {
        if (st.mixChart) { try { st.mixChart.destroy(); } catch (e) {} }
        st.mixChart = buildMixDoughnut(
          mixCv, keys2,
          keys2.map(function(k) { return im2.by_type[k]; }),
          keys2.map(function(k) { return MIX_COLORS[k] || '#CCD5E1'; }),
          function(item) {
            // [v2.2.0.9] THE SLICE READ ("75,8% (R$ 3.784,84)") +
            // [v2.2.0.10] the dataIndex key (Chart.js 4 — never
            // `index`, the v2 leftover behind the old literal "0% ()")
            var k = keys2[item.dataIndex];
            var p = (im2.pct && im2.pct[k] != null) ? im2.pct[k] : 0;
            var br = (im2.by_type_br && im2.by_type_br[k]) || '';
            return String(p).replace('.', ',') + '% (' + br + ')';
          });
      }
    }
    var tkCv = pane.querySelector('#prov-tk-chart');
    if (tkCv && typeof Chart !== 'undefined' && j.income_mix &&
        j.income_mix.by_ticker) {
      var tkKeys = Object.keys(j.income_mix.by_ticker);
      if (tkKeys.length) {
        if (st.tkChart) { try { st.tkChart.destroy(); } catch (e) {} }
        // [v2.2.0.9] THE PER-TICKER PALETTE — each ticker wears its OWN
        // _pieColors slot (the same ring palette the 🏭/🎯 alocação
        // donuts ride), matching the legend dots' inline colors
        st.tkChart = buildMixDoughnut(
          tkCv, tkKeys,
          tkKeys.map(function(k) {
            return j.income_mix.by_ticker[k].v;
          }),
          _pieColors(tkKeys.length),
          function(item) {
            // the slice read's own twin — "11,8% (R$ 590,56)",
            // `dataIndex` per Chart.js 4
            var t = j.income_mix.by_ticker[tkKeys[item.dataIndex]] || {};
            var p = t.pct != null ? t.pct : 0;
            return String(p).replace('.', ',') + '% (' + (t.br || '') + ')';
          });
      }
    }
  }

  // The 📋 Eventos recebidos pane — [v2.2.0.8] THE RESTRUCTURE: the
  // KPI row, the Meta bars, the donuts and the 🪙 Por ativo table
  // moved to the 📊 Visão geral pane (renderProvVisao); what stays
  // here is what the tab's own name promises — the type pills, the
  // 🔥 ano × mês heatmap and the events table.
  function renderProvEventos(j) {
    var pane = $('cart-prov-eventos');
    if (!pane) return;
    var html = '';
    // [v2.1.5] TYPE PILLS — "Todos · Dividendo · JCP · Rendimento ·
    // Restituição" (type_keys div/jcp/rend/rest; at_monetaria exists
    // in the palette but the roadmap keeps the four + Todos). They
    // filter ONLY the events table CLIENT-SIDE: the heatmap cells are
    // pre-aggregated server-side and cannot be split per-type, so the
    // map gets visually DIMMED while a type filter is on (the wrapper's
    // own title explains — never a silent lie). The state rides the
    // [v2.2.2.5] MOVED-IN _provFilterState (the spinoff-prep step: it
    // used to live in 60-alerts-global.js while THIS page is its only
    // consumer — a plain-script global is one shared scope, so the
    // move is inert at runtime; the state now lives next to the code
    // that reads it).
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
    var html = kpiCardsHtml('carteira:previsao',
      [wk(30), wk(60), wk(90)]);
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
        // [v2.1.14] the countdown sort: server-computed days_to_pay;
        // "sem data" rows sort LAST (the 9999 sentinel keeps them
        // there in every direction).
        if (sk === 'days') {
          if (r.no_pay_date) return 999999;
          return (typeof r.days_to_pay === 'number') ? r.days_to_pay : 999998;
        }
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
      // [v2.1.14] mistral proposal 4 — "dinheiro em N dias": the derived
      // countdown column (days from today to the pay date; "sem data"
      // sorts last and is flagged; overdue reads negative + red).
      '<th class="th-num fc-sortable" data-fc-sort="days">💰 Em (dias)</th>' +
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
      // [v2.1.14] "dinheiro em N dias" — the planning read without
      // mental arithmetic per row: hoje / em N dias / N dias atrás
      // (overdue, red); "sem data" carries the muted badge.
      var daysCell;
      if (r.no_pay_date) {
        daysCell = '<span class="muted" title="Evento sem data de ' +
          'pagamento anunciada — ordenado no fim">sem data</span>';
      } else if (typeof r.days_to_pay === 'number') {
        if (r.days_to_pay === 0) {
          daysCell = '<b class="val-zero">hoje</b>';
        } else if (r.days_to_pay > 0) {
          daysCell = '<span>em ' + r.days_to_pay + 'd</span>';
        } else {
          daysCell = '<b class="val-neg" title="Data de pagamento já ' +
            'passou">' + (-r.days_to_pay) + 'd atrás</b>';
        }
      } else {
        daysCell = '<span class="muted">—</span>';
      }
      h += '<tr' + (r.short ? ' class="liq-thin"' : '') + '>' +
        '<td class="cart-tk"><a href="/webui/company/' + encodeURIComponent(r.ticker) + '">' +
          tkPillHtml(r.ticker) + '</a></td>' +
        '<td>' + provTypeBadge(st.provFc, r.type_key, r.type) + '</td>' +
        '<td><b>' + esc(r.pay_br || r.pay || '—') + '</b></td>' +
        '<td class="val-val">' + daysCell + '</td>' +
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
  function loadCaixa(boxId) {
    // [v2.2.0] the user-level 💰 Caixa surface reuses this whole pair —
    // the target box is a parameter (the account page's own call sites
    // pass nothing and keep the historic cart-caixa id); the flight
    // token + scope guard make a cross-pane repaint impossible.
    st.caixaBox = boxId || 'cart-caixa';
    var box = $(st.caixaBox);
    if (!box) return;
    // [v2.0.10] The flight token (the external review's 1.10): a slow
    // in-flight response for account A used to land AFTER the switch to
    // account B and overwrite B's freshly rendered pane — every lazy
    // view now bumps its own counter and a superseded flight (success
    // OR rejection) renders nothing.
    var gen = (st.caixaGen = (st.caixaGen || 0) + 1);
    // [v2.2.0.1] openai F6 — the Caixa container's own charts (the
    // saldo curve) die BEFORE the loading swap detaches the canvas;
    // the projection pane's own charts are destroyed by
    // loadCaixaProj's own guard below (this box and the proj pane are
    // different containers).
    destroyChartsIn(box);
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

  // [v2.2.1.15] THE SALDO SPARKLINE RETIRED (the user's ask: the
  // saldo-trajectory card left the Caixa tab — the 🔮 Projeção pane's
  // own projected-balance line and the 💳 Movimentações table's own
  // running numbers own the story now; the implicit drill-down
  // below stays). The v2.2.1.5 sparkline builder function + its
  // spark-card CSS rules left with the card.

  function renderCaixa(j) {
    var box = $(st.caixaBox || 'cart-caixa');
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
        loadCaixa(st.caixaBox);
      });
    });
    var pane = $('cart-caixa-mov');
    if (!pane) return;
    var html = kpiCardsHtml('carteira:caixa', j.kpis);
    // [v2.2.1.15] the saldo sparkline card RETIRED (the user's ask —
    // see the note above); the movements table owns the page.
    // Stash the rows for the edit modal (id → row).
    st.fundRows = {};
    (j.movements || []).forEach(function(m) { st.fundRows[m.id] = m; });
    // [v2.2.0] the user-level pane: which account each movement hit
    // (the account-scoped view is one lane by design; the user scope
    // walks every account's ledger — the column names them).
    var _accName = function(aid) {
      var a = (st.accounts || []).filter(function(x) {
        return x.id === aid; })[0];
      return a ? ((a.broker || 'Sem corretora') + ' · ' + (a.name || ''))
               : '—';
    };
    var _userScope = st.level && st.level.kind === 'user';
    html += '<div class="cart-sec-head"><h3>💳 Movimentações de caixa' +
      (_userScope ? ' — todas as contas' : '') + '</h3>' +
      '<button class="cart-btn" data-act="fund" ' +
      'title="Registrar aporte ou retirada nesta conta">➕ Movimentação</button></div>';
    if ((j.movements || []).length) {
      html += '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Data</th><th>Tipo</th>' +
        (_userScope ? '<th>Conta</th>' : '') +
        '<th class="th-num">Valor</th><th>Nota</th><th></th></tr></thead><tbody>' +
        j.movements.map(function(m) {
          var cls = m.kind === 'aporte' ? 'val-pos' : 'val-neg';
          var sign = m.kind === 'aporte' ? '+' : '−';
          return '<tr>' +
            '<td>' + esc(m.date_br) + '</td>' +
            '<td>' + (m.kind === 'aporte' ? '➕ Aporte' : '➖ Retirada') + '</td>' +
            (_userScope
              ? '<td class="cart-name" title="' + esc(_accName(m.account_id)) +
                '">' + esc(_accName(m.account_id)) + '</td>'
              : '') +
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
    // [v2.2.1.5] THE IMPLICIT-CASH DRILL-DOWN (the roadmap's item —
    // "a drill-down on the implicit-cash lines… the 'where did this
    // cash number come from' answer, one click deep"): every implicit
    // fill as its own line — date × account × value — collapsible
    // under the movements table, reconcilable line by line against
    // the brokerage statement. Registering the real aporte on the same
    // date replaces the line (the ledger's own ⓘ tooltip says so).
    if ((j.implicit_rows || []).length) {
      html += '<details class="cart-implicit-details">' +
        '<summary>🔍 Aportes implícitos — ' + esc(String(j.implicit_count)) +
        ' linha(s) · ' + esc(String(j.implicit_total_br || '—')) +
        ' <span class="muted">(clique para ver data × conta × valor)</span></summary>' +
        '<div class="cart-table-wrap" style="max-height:320px;overflow-y:auto;">' +
        '<table class="val-table cart-table"><thead><tr><th>Data</th>' +
        '<th>Conta</th><th class="th-num">Valor implícito</th></tr></thead><tbody>' +
        j.implicit_rows.map(function(r) {
          return '<tr><td>' + esc(r.date_br || '') + '</td>' +
            '<td class="cart-name" title="' + esc(r.account_name || '') +
            '">' + esc(r.account_name || r.account_id || '—') + '</td>' +
            '<td class="val-val"><span class="val-warn">+ ' +
            esc(r.amount_br || '—') + '</span></td></tr>';
        }).join('') + '</tbody></table></div>' +
        '<p class="cart-note-line">Cada linha é uma compra sem saldo na ' +
        'própria data — o caixa inventou a cobertura. Registre o aporte ' +
        'real na mesma data (➕ Movimentação) para substituí-la.</p>' +
        '</details>';
    }
    if ((j.notes || []).length) {
      html += '<ul class="cart-notes-list">' +
        j.notes.map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
        '</ul>';
    }
    // [v2.2.0.1] THE AUDIT LEDGER (the user's report: "i deleted a
    // double transaction ... it adds funds to my account but it doesnt
    // show the credit on caixa or anywhere") — every line of the walk,
    // newest first: aportes, retiradas, the IMPLICIT fills, proventos
    // creditados, compras, vendas — each with the running saldo after
    // it. The saldo is now fully reconcilable against the broker
    // statement, line by line (the roadmap's "Cash ledger audit-trail
    // UI" — closed).
    if ((j.ledger || []).length) {
      var KIND_CLS = { dep: 'val-pos', wd: 'val-neg', imp: 'val-warn',
                       div: 'val-pos', buy: 'val-neg', sell: 'val-pos' };
      var KIND_TIP = {
        dep: 'Aporte registrado', wd: 'Retirada registrada',
        imp: 'Aporte IMPLÍCITO — a compra não tinha saldo na data; o caixa inventou a cobertura. Registre o aporte real para substituir esta linha.',
        div: 'Provento creditado (data de pagamento)',
        buy: 'Compra (custo com taxas)', sell: 'Venda (líquido de taxas)' };
      // [v2.2.0.2] THE USER'S READ ("there is a scroll bar on the right
      // side, making it difficult to visualise everything, just show
      // everything or pages of 100 items"): the vertical scroll box is
      // GONE — the livro pages 100 lines at a time, with the controls
      // and the page count right under the table (the newest first
      // order keeps page 1 = the freshest lines).
      var LEDGER_PAGE = 100;
      var ledgerRows = j.ledger || [];
      var totalPages = Math.max(1, Math.ceil(ledgerRows.length / LEDGER_PAGE));
      // [v2.2.0.3] openai F10 — the page rides its OWN scope: the old
      // shared st.ledgerPage carried page 4 from a big account into a
      // user scope that also had 4+ pages (a stale view where page 1's
      // freshest lines were expected). Changing scope restarts at 0.
      var _ledgerScope = scopeStr() + '|' + st.caixaBox;
      if (st.ledgerPage === undefined || st.ledgerPage >= totalPages ||
          st.ledgerPageScope !== _ledgerScope) {
        st.ledgerPage = 0;
        st.ledgerPageScope = _ledgerScope;
      }
      var pg = Math.min(st.ledgerPage, totalPages - 1);
      var slice = ledgerRows.slice(pg * LEDGER_PAGE,
                                   (pg + 1) * LEDGER_PAGE);
      var _rowHtml = function(e) {
        var cls = KIND_CLS[e.kind] || '';
        return '<tr>' +
          '<td>' + esc(e.date_br) + '</td>' +
          '<td><span class="' + (e.kind === 'imp' ? 'ledger-imp' : '') +
            '" title="' + esc(KIND_TIP[e.kind] || '') + '">' + esc(e.label) +
            (e.kind === 'imp' ? ' <span class="val-info">ⓘ</span>' : '') +
            '</span></td>' +
          (_userScope
            ? '<td class="cart-name" title="' + esc(_accName(e.account_id)) +
              '">' + esc(_accName(e.account_id)) + '</td>'
            : '') +
          '<td class="val-val"><span class="' + cls + '">' +
            valNumHtml(e.amount_br) + '</span></td>' +
          '<td class="val-val">' + valNumHtml(e.balance_br) + '</td></tr>';
      };
      html += '<div class="cart-sec-head"><h3>📖 Livro de caixa — a auditoria do saldo</h3></div>' +
        '<div><table class="val-table cart-table"><thead><tr>' +
        '<th>Data</th><th>Linha</th>' +
        (_userScope ? '<th>Conta</th>' : '') +
        '<th class="th-num">Valor</th>' +
        '<th class="th-num">Saldo após a linha</th></tr></thead><tbody>' +
        slice.map(_rowHtml).join('') + '</tbody></table></div>';
      if (totalPages > 1) {
        html += '<div class="ledger-pager">' +
          '<button class="cart-btn ledger-pg-btn" data-ledgerpg="' + (pg - 1) +
            '" title="Página anterior"' + (pg === 0 ? ' disabled' : '') +
            '>◀ Anterior</button>' +
          '<span class="ledger-pg-read">Página ' + (pg + 1) + ' de ' +
            totalPages + ' · ' + ledgerRows.length + ' linhas</span>' +
          '<button class="cart-btn ledger-pg-btn" data-ledgerpg="' + (pg + 1) +
            '" title="Próxima página"' +
            (pg >= totalPages - 1 ? ' disabled' : '') +
            '>Próxima ▶</button>' +
          '</div>';
      }
      html += '<div class="cart-notes-list" style="margin-top:6px"><p>ℹ️ Cada linha do saldo, na ordem em que o caixa andou — compras, vendas, proventos e os aportes implícitos incluídos. Excluir uma transação remove a linha dela daqui (e de qualquer aporte implícito que ela criou).</p></div>';
    }
    pane.innerHTML = html;
    // [v2.2.0.2] the livro's pager (100 rows a page)
    pane.querySelectorAll('[data-ledgerpg]').forEach(function(b) {
      b.addEventListener('click', function() {
        var p = parseInt(b.getAttribute('data-ledgerpg'), 10);
        if (!isNaN(p) && p >= 0) {
          st.ledgerPage = p;
          loadCaixa(st.caixaBox);
        }
      });
    });
    if (tab === 'proj') loadCaixaProj();
  }

  // [v2.1.10] THE 🔮 PROJEÇÃO pane's own fetch + render — the 90-day
  // projected balance walk (GET /projection), the same lazy-view cadence.
  function loadCaixaProj() {
    var pane = $('cart-caixa-proj');
    if (!pane) return;
    var gen = (st.caixaProjGen = (st.caixaProjGen || 0) + 1);
    // [v2.2.0.1] openai F6 — the same leak the Fees pane had (F1):
    // destroy BEFORE the innerHTML swap (the projection chart's old
    // instance kept its resize observer alive across tab flips).
    destroyChartsIn(pane);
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
    var html = kpiCardsHtml('carteira:projecao', j.kpis);
    // [v2.1.14] THE ACCOUNT-LEVEL WARNING: the projection now walks
    // each account separately — one account in overdraft while the
    // consolidated curve stays positive is the real funding
    // constraint (account A's cash never funded account B's scheduled
    // buy, whatever the sum says).
    if (j.warning_br) {
      html += '<div class="home-note">' + esc(j.warning_br) + '</div>';
    }
    if (j.overdraft && !j.warning_br) {
      html += '<div class="home-note">⚠️ Estouro projetado: o saldo chega a ' +
        '<b>' + valEsc(j.min_br) + '</b> em ' + esc(j.min_date_br) +
        ' — uma retirada/aporte cobre antes da data.</div>';
    }
    // [v2.1.14] the PER-ACCOUNT end-state table (one row per account:
    // the projected end balance + the walk's minimum — the funding
    // read per broker, not just the sum).
    if ((j.per_account || []).length > 1) {
      html += '<div class="cart-sec-head"><h3>🏦 Por conta — projeção 90d</h3></div>' +
        '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Conta</th><th class="th-num">Mínimo projetado</th>' +
        '<th class="th-num">Data do mínimo</th>' +
        '<th class="th-num">Saldo no fim</th></tr></thead><tbody>' +
        j.per_account.map(function(a) {
          var neg = (typeof a.min === 'number') && a.min < 0;
          return '<tr' + (neg ? ' class="liq-thin"' : '') + '>' +
            '<td class="cart-name">' + esc(a.account || '—') + '</td>' +
            '<td class="val-val">' + (neg
              ? '<b class="val-neg" title="Conta em descoberto na projeção">' +
                esc(a.min_br) + '</b>'
              : valNumHtml(a.min_br)) + '</td>' +
            '<td>' + esc(a.min_date_br || '—') + '</td>' +
            '<td class="val-val">' + valNumHtml(a.end_balance_br) + '</td></tr>';
        }).join('') + '</tbody></table></div>';
    }
    if ((j.events || []).length) {
      html += '<div class="cart-sec-head"><h3>🔮 Saldo projetado — 90 dias</h3></div>' +
        // [v2.1.15] THE COMBO (the user's daily.png idea — the Google
        // Charts look): ONE canvas — the day's NET flow as COLUMNS on
        // the left axis + the saldo walks as LINES on the right axis
        // (the consolidated line, and with 2+ accounts each account's
        // own lane in the SAME combo). The old second canvas ("Saldo
        // projetado por conta") read as the identical chart at a
        // single-account scope (the user's report: "now has identical
        // 2 charts") — the lanes joining the same canvas ends that
        // class of duplication for every scope at once.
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
    // [v2.1.15] the pre-combo lanes chart's own stash dies the same
    // death (its canvas is gone from the pane — the by-id destroy can
    // never find it again; a stale Chart.js registration would leak).
    if (st.projAccChart) { try { st.projAccChart.destroy(); } catch (e) {} }
    st.projAccChart = null;
    var th = chartTheme();
    var labels = j.chart.data.labels || [];
    // dataset[0] rides the walk, dataset[1] the day's NET flow (the
    // backend's combo contract — both aligned to the same grid).
    var ds = (j.chart.data.datasets || []);
    var walk = (ds[0] || {}).data || [];
    var flows = (ds[1] && ds[1].data) || [];
    // [v2.1.15] THE COMBO (the user's daily.png idea — the Google
    // Charts look): the day's NET flow as COLUMNS on the LEFT axis
    // (green in / red out — the house signed vocabulary) + the saldo
    // walks as LINES on the RIGHT axis. The lines paint over the
    // columns (order 0..1 vs the columns' order 4 — the DRE precedent).
    var flowColors = flows.map(function(v) {
      return (v === null || v === undefined) ? '#22c55e'
        : (v >= 0 ? '#22c55e' : '#ef4444');
    });
    var comboDs = [{
      type: 'bar', label: 'Fluxo do dia', data: flows,
      backgroundColor: flowColors, borderWidth: 0,
      yAxisID: 'y', order: 4,
    }, {
      type: 'line', label: 'Saldo projetado', data: walk,
      borderColor: '#0d9488', backgroundColor: '#0d9488',
      pointRadius: 0, tension: 0.1, spanGaps: true, fill: false,
      yAxisID: 'y1', order: 0,
    }];
    // [v2.1.14] the account lanes — the SAME combo now (the second
    // canvas is gone): only with 2+ lanes (a single-account scope's
    // lane IS the consolidated line — drawing both was the "identical
    // 2 charts" report). The palette starts PAST the consolidated
    // teal so no lane repeats the headline color.
    var accPalette = ['#b45309', '#7c3aed', '#dc2626', '#0369a1',
                      '#65a30d'];
    var accDs = (j.chart_accounts && j.chart_accounts.datasets) || [];
    if (accDs.length > 1) {
      accDs.forEach(function(d, i) {
        comboDs.push({
          type: 'line', label: d.label || ('Conta ' + (i + 1)),
          data: d.data || [],
          borderColor: accPalette[i % accPalette.length],
          backgroundColor: accPalette[i % accPalette.length],
          pointRadius: 0, tension: 0.1, spanGaps: true, fill: false,
          yAxisID: 'y1', order: 1,
        });
      });
    }
    st.projChart = new Chart(cv.getContext('2d'), {
      type: 'bar',
      data: { labels: labels, datasets: comboDs },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: true, labels: { color: th.text } },
          tooltip: { callbacks: {
            title: function(items) {
              return fmtDate(items[0].label);
            },
            label: function(ctx) {
              return ctx.dataset.label + ': R$ ' +
                Number(ctx.parsed.y).toLocaleString('pt-BR',
                  { minimumFractionDigits: 2 });
            },
          } },
        },
        scales: {
          x: {
            grid: { color: th.grid }, ticks: { color: th.text, maxTicksLimit: 8,
              callback: function(v) { return fmtDate(this.getLabelForValue(v)); } },
          },
          y: { position: 'left',
               grid: { color: th.grid },
               ticks: { color: th.text,
                        callback: function(v) { return fmtCompact(v); } },
               title: { display: true, text: 'Fluxo do dia (R$)' } },
          y1: { position: 'right',
                grid: { drawOnChartArea: false },
                ticks: { color: th.text,
                         callback: function(v) { return fmtCompact(v); } },
                title: { display: true, text: 'Saldo (R$)' } },
        },
      },
    });
  }

  // The aporte/retirada form — [v2.2.0.8] a PANEL SECTION now (the
  // user's ask: the ➕ Movimentação box opens in the right side bar,
  // never a modal). The fields/masks/errors live on; the section's
  // wrapper keeps the cart-fund-modal id so every $() lookup answers.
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
    var msg = $('cart-fund-msg');
    if (msg) msg.textContent = '';
    // [v2.2.0.8] the PANEL door — the section opens like ⚙️ (the
    // form itself lives in base.html's sp-sec-mov)
    if (typeof window.__spOpen === 'function') window.__spOpen('mov');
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
      // [v2.2.0.8] the panel section closes (the old dialog's close)
      if (typeof window.__spClose === 'function') window.__spClose();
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
      // [v2.2.0.8] the panel section closes (the old dialog's close)
      if (typeof window.__spClose === 'function') window.__spClose();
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
    // [v2.1.14] THE AGENDA'S OWN PILLS — the Agenda pane + the new 📊
    // Projeção 12m tab (qwen's v2.1.13 review: the dividend calendar
    // answers "how much per month NEXT year"). Same pill-bar pattern
    // the 💰 Caixa view wears; the proj pane lazy-loads its own payload.
    var tab = st.agendaTab || 'agenda';
    var apill = function(key, label, tip) {
      return '<button class="cart-pill' + (tab === key ? ' is-active' : '') +
        '" data-agendatab="' + key + '" title="' + esc(tip) + '">' + label +
        '</button>';
    };
    var html = '<div class="cart-viewbar cart-subviewbar"><div class="cart-pills" role="group" aria-label="Agenda">' +
      apill('agenda', '📅 Agenda',
        'Próximas datas com + pagamentos + recebimentos + agendamentos') +
      apill('proj12', '📊 Projeção 12m',
        'A renda recorrente projetada mês a mês: o padrão histórico de ' +
        'pagamentos × a quantidade atual — com piso/teto') +
      '</div></div>' +
      '<div id="cart-agenda-main" class="cart-view"' +
        (tab === 'agenda' ? '' : ' hidden') + '>';
    html += kpiCardsHtml('carteira:agenda', j.kpis);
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
    // [v2.1.14] close the main pane + the lazy proj12 pane; the pill
    // clicks swap visibility (the stash keeps the agenda render — no
    // refetch for the tab you just left).
    html += '</div>' +
      '<div id="cart-agenda-proj12" class="cart-view"' +
        (tab === 'proj12' ? '' : ' hidden') + '></div>';
    box.innerHTML = html;
    box.querySelectorAll('[data-agendatab]').forEach(function(b) {
      b.addEventListener('click', function() {
        var want = b.getAttribute('data-agendatab');
        if (want === (st.agendaTab || 'agenda')) return;
        st.agendaTab = want;
        var main = $('cart-agenda-main'), proj = $('cart-agenda-proj12');
        box.querySelectorAll('[data-agendatab]').forEach(function(x) {
          x.classList.toggle('is-active',
            x.getAttribute('data-agendatab') === want);
        });
        if (main) main.hidden = (want !== 'agenda');
        if (proj) {
          proj.hidden = (want !== 'proj12');
          if (want === 'proj12') loadProj12();
        }
      });
    });
    if (tab === 'proj12') loadProj12();
  }

  // [v2.1.14] 📊 Projeção 12m — the pane's own lazy fetch + render
  // (GET /projecao12, the same walk the Painel card reads; the flight
  // token discipline every lazy pane wears).
  function loadProj12() {
    var pane = $('cart-agenda-proj12');
    if (!pane) return;
    var gen = (st.proj12Gen = (st.proj12Gen || 0) + 1);
    pane.innerHTML = '<span class="loading">⏳ Projetando os próximos 12 meses…</span>';
    api('GET', '/projecao12?scope=' + encodeURIComponent(scopeStr()))
      .then(function(res) {
        if (gen !== st.proj12Gen) return;
        renderProj12(res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' });
      })
      .catch(function(err) {
        if (gen !== st.proj12Gen) return;
        renderProj12({ _error: 'Erro: ' + err.message });
      });
  }

  function renderProj12(j) {
    var pane = $('cart-agenda-proj12');
    if (!pane) return;
    if (j._error) {
      pane.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
      return;
    }
    if (j.empty) {
      pane.innerHTML = '<div class="cart-empty"><h3>💡 Sem dados ainda</h3>' +
        '<p>' + esc(j.note || 'Sem posições compradas para projetar.') + '</p></div>';
      return;
    }
    var html = kpiCardsHtml('carteira:renda-projetada', j.kpis);
    html += '<div class="cart-sec-head"><h3>📊 Renda mensal projetada — 12 meses</h3></div>' +
      '<div class="cart-chart-box"><canvas id="cart-proj12-chart" height="130"></canvas></div>';
    // the monthly table: mês · piso · base · teto (the firm months
    // marked — announced beats pattern).
    if ((j.monthly || []).length) {
      // [v2.1.15] openai P2 — the three-state chips: ✅ anunciado /
      // 🔵 padrão / 🔶 misto (the old binary painted a whole month
      // "anunciado" when ONE ticker was announced); the OBS column
      // carries the historical observation count behind the pattern
      // (the evidence the band is an observed min/max, not a
      // statistical interval).
      html += '<div class="cart-sec-head"><h3>📅 Mês a mês</h3></div>' +
        '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Mês</th><th class="th-num">Piso</th>' +
        '<th class="th-num">Base (padrão)</th><th class="th-num">Teto</th>' +
        '<th>Origem</th>' +
        '<th class="th-num" title="Observações históricas por trás do padrão do mês — a evidência do piso/teto">Obs. ⓘ</th>' +
        '<th>Maiores contribuições</th></tr></thead><tbody>' +
        j.monthly.map(function(m) {
          var st_chip;
          var s = m.status || (m.firm ? 'firm' : 'pattern');
          if (s === 'firm') {
            st_chip = '<span class="val-pos" title="Todo o dinheiro do mês está em eventos já anunciados (com data de pagamento)">✅ anunciado</span>';
          } else if (s === 'mixed') {
            st_chip = '<span style="color:#b45309;font-weight:600" title="' + valEsc(
              'Mês MISTO: ' + (m.firm_br || '—') + ' anunciado + ' + (m.pattern_br || '—') +
              ' pelo padrão histórico') + '">🔶 misto</span>';
          } else {
            st_chip = '<span class="muted" title="Padrão histórico (nenhum evento anunciado no mês)">🔵 padrão</span>';
          }
          return '<tr>' +
            '<td><b>' + esc(m.label) + '</b></td>' +
            '<td class="val-val">' + valNumHtml(m.low_br) + '</td>' +
            '<td class="val-val">' + valNumHtml(m.base_br) + '</td>' +
            '<td class="val-val">' + valNumHtml(m.high_br) + '</td>' +
            '<td>' + st_chip + '</td>' +
            '<td class="val-val">' + (m.n_obs ? esc(String(m.n_obs)) : '—') + '</td>' +
            '<td class="cart-name">' + ((m.top || []).map(function(t) {
              return esc(t[0]) + ' (' + valEsc(fmtBRL(t[1])) + ')';
            }).join(' · ') || '—') + '</td></tr>';
        }).join('') + '</tbody></table></div>';
    }
    // [v2.1.15] the undated pool — announced money that has NO payment
    // date yet (never a fabricated month).
    if (j.undated_note) {
      html += '<div class="home-note">🔶 ' + esc(j.undated_note) + '</div>';
    }
    // the per-ticker contribution table.
    if (j.by_ticker && (j.by_ticker.rows || []).length) {
      html += '<div class="cart-sec-head"><h3>🎯 Por ativo — renda 12m estimada</h3></div>' +
        '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        (j.by_ticker.columns || []).map(function(c) {
          return '<th class="th-num">' + esc(c) + '</th>';
        }).join('') + '</tr></thead><tbody>' +
        j.by_ticker.rows.map(function(r) {
          return '<tr>' + r.map(function(c, ci) {
            return '<td' + (ci > 0 ? ' class="val-val"' : '') + '>' +
              (ci === 0
                ? '<a href="/webui/company/' + encodeURIComponent(c) + '">' +
                  tkPillHtml(c) + '</a>'
                : esc(String(c))) + '</td>';
          }).join('') + '</tr>';
        }).join('') + '</tbody></table></div>';
    }
    if (j.note) {
      html += '<div class="cart-sec-head"></div><div class="home-note">' +
        esc(j.note) + '</div>';
    }
    pane.innerHTML = html;
    // the chart: base solid + piso/teto dashed (the same theme the
    // caixa projection chart wears).
    var cv = $('cart-proj12-chart');
    if (!cv || typeof Chart === 'undefined' || !j.chart) return;
    if (st.proj12Chart) { try { st.proj12Chart.destroy(); } catch (e) {} }
    st.proj12Chart = null;
    var th = chartTheme();
    st.proj12Chart = new Chart(cv.getContext('2d'), {
      type: 'line',
      data: {
        labels: j.chart.labels || [],
        datasets: (j.chart.datasets || []).map(function(d, i) {
          var main = i === 0;
          return {
            label: d.label || '',
            data: d.data || [],
            borderColor: main ? '#0d9488' : (i === 1 ? '#b45309' : '#0369a1'),
            backgroundColor: main ? '#0d9488' : (i === 1 ? '#b45309' : '#0369a1'),
            pointRadius: 0, tension: 0.1, spanGaps: true, fill: false,
            borderDash: d.dash ? [4, 4] : undefined,
            borderWidth: main ? 2 : 1,
          };
        }),
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: true, labels: { color: th.text } } },
        scales: {
          x: { grid: { color: th.grid }, ticks: { color: th.text } },
          y: { grid: { color: th.grid }, beginAtZero: true,
               ticks: { color: th.text,
                        callback: function(v) { return 'R$ ' + Number(v).toLocaleString('pt-BR'); } } },
        },
      },
    });
  }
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
  // ── [v2.2.2.2] 🕵️ INSIDERS — the carteira's own insider read ────────
  // The user's ask: "add relative info about insiders actions related
  // to the companies each carteira holds — besides clusters for now
  // lets do just clusters eventually we can expand to add Últimas
  // Movimentações as well". The payload is the portfolio-scoped
  // cluster feed (both sides, chronological — the service walks the
  // held tickers through the windowed VLMO reads); the renderer is a
  // timeline table: Ticker (pill + link to the company's Insiders
  // page) · Lado · Semana · Registros · Volume.
  function loadInsiders() {
    var box = $('cart-insiders');
    if (!box) return;
    var gen = (st.insidersGen = (st.insidersGen || 0) + 1);
    var wantScope = scopeStr();
    box.innerHTML = '<span class="loading">⏳ Lendo clusters de insiders…</span>';
    api('GET', '/insiders?scope=' + encodeURIComponent(wantScope))
      .then(function(res) {
        if (gen !== st.insidersGen || scopeStr() !== wantScope) return;
        renderInsiders(res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' });
      })
      .catch(function(err) {
        if (gen !== st.insidersGen) return;
        renderInsiders({ _error: 'Erro: ' + err.message });
      });
  }

  function renderInsiders(j) {
    var box = $('cart-insiders');
    if (!box) return;
    if (j._error) {
      box.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
      return;
    }
    // [v2.2.2.3] openai F4 — the FAILURE DISCLOSURES render before any
    // empty-state early return: the old `if (j.empty) return` branch
    // painted "Nenhum cluster" over a failed read (the failed note
    // below it was unreachable) and the not_synced answer never got
    // its own card. The flow now: rows → partial note → not-synced
    // card → and only a genuinely clean read owns the empty message.
    var rows = j.rows || [];
    var days = j.window_days || 90;
    var ns = !!j.vlmo_not_synced;
    var failed = j.failed || [];
    var html = kpiCardsHtml([
      { label: 'Papéis monitorados', value: String((j.held || []).length),
        tooltip: 'Tickers que este escopo MANTÉM (posições longas) — ' +
                 'cada um lido na janela de ' + days + ' dias' },
      { label: 'Clusters na janela', value: String(rows.length),
        tooltip: 'Semanas com ≥3 registros de compra OU de venda em um ' +
                 'mesmo papel — o timeline abaixo, mais recentes primeiro' },
    ]);
    if (rows.length) {
      // [v2.2.2.3] U2 — NEWEST-FIRST (the user's ask: the old
      // oldest-first read became today→past — the service sorts week
      // desc; the heading says what it does)
      html += '<div class="cart-sec-head"><h3>🕵️ Clusters de insider ' +
        '· mais recentes primeiro <span class="muted">(últimos ' + days +
        ' dias)</span></h3></div>' +
        '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        // [v2.2.2.4] U1 — ONE column vocabulary with the Painel's 🏢
        // card: Ticker · Lado · Registros · Semana · Volume (the old
        // Semana↔Registros order was the card's alone)
        // [v2.2.2.5] THE HEADER ALIGNMENT (the user's report: "header
        // with column names are not aligned with the data"): the
        // numeric columns' th rides th-num so each label sits over
        // its right-aligned cells — a left th over a right td was the
        // skew the user saw on this table.
        // [v2.2.2.6] THE RESIDUE (the user's re-report): th-num alone
        // right-aligned the label INSIDE a 291px auto column — the
        // "Registros" text floated far from its 1-digit data (the
        // surplus width the 100%-stretched table hands the column).
        // th-pill (width:1% + nowrap, the vocabulary the pill columns
        // own) shrinks the count column to its own content: the label
        // sits directly over the count, and the surplus lands on the
        // wide Volume tail where it belongs.
        '<th>Ticker</th><th>Lado</th><th class="th-num th-pill">Registros</th>' +
        '<th>Semana</th><th class="th-num">Volume</th>' +
        '</tr></thead><tbody>' +
        rows.map(function(r) {
          var buy = r.side === 'compra';
          // [v2.2.2.4-fix1] the VOLUME wears the side's own color + the
          // compact dd/mm week — the SAME vocabulary the Painel's 🏢
          // card now owns (the user's fit/color asks, adapted to this
          // table as well); the row tooltip keeps the full week date.
          // [v2.2.2.5] the week carries the YEAR back (the user's ask —
          // dd/mm/aa via the payload's week_c, the tooltip keeping the
          // full date) + a ZERO volume stays unadorned (the payload's
          // numeric vol decides — the mensal table's own zero rule)
          var volCls = (typeof r.vol === 'number'
                        ? (r.vol > 0 ? (buy ? 'val-pos' : 'val-neg') : '')
                        : (buy ? 'val-pos' : 'val-neg'));
          return '<tr>' +
            '<td><a class="cart-tk" href="' + esc(r.href ||
              ('/webui/company/' + encodeURIComponent(r.ticker) + '/insiders')) +
              '" title="Abrir a página de insiders de ' + esc(r.ticker) + '">' +
              tkPillHtml(r.ticker) + '</a></td>' +
            '<td><span class="prov-badge prov-badge-' + (buy ? 'compras' : 'vendas') +
              '">' + (buy ? 'compra' : 'venda') + '</span></td>' +
            '<td class="val-val">' + esc(String(r.count != null ? r.count : '—')) + '</td>' +
            '<td title="' + esc('semana de ' + (r.week_br || '—')) + '">' +
              esc(String(r.week_c != null ? r.week_c
                : (r.week_br || '—').slice(0, 5))) + '</td>' +
            '<td class="val-val"><span class="' + volCls +
              '" title="' + esc(r.vol_br || '') + '">' +
              esc(r.vol_br || '—') + '</span></td>' +
            '</tr>';
        }).join('') + '</tbody></table></div>';
    }
    if (failed.length) {
      html += '<div class="cart-note" style="display:block">' +
        'VLMO indisponível para ' + esc(failed.join(', ')) +
        ' — leitura parcial.</div>';
    }
    if (ns) {
      html += '<div class="cart-empty"><h3>🕵️ VLMO não sincronizado</h3>' +
        '<p>' + esc(j.empty ||
          'A fonte vlmo (CVM) não está sincronizada — sincronize-a na ' +
          'página Sincronização para ler os clusters.') + '</p></div>';
    }
    if (!rows.length && !failed.length && !ns) {
      html += '<div class="cart-empty"><h3>🕵️ Nenhum cluster de insider</h3>' +
        '<p>' + esc(j.empty ||
          ('Nenhuma semana com ≥3 registros de compra ou venda nos ' +
           'últimos ' + days + ' dias nos papéis mantidos.')) + '</p></div>';
    }
    box.innerHTML = html;
  }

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
    // [v2.1.15] the Diário auto-refresh dies with every re-render (the
    // loader runs on every tab switch/scope change — the fresh pane
    // re-arms its own timer only while visible).
    if (st.perfDiarioTimer) {
      clearInterval(st.perfDiarioTimer);
      st.perfDiarioTimer = null;
    }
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
    // [v2.1.15.4] 🔴 LIVE replaces 📅 Diário (the user's rename) and
    // grows its OWN sub-pill bar (Anual - Mensal - Diário, the user's
    // ask); a stale 'diario' selection (the legacy deep link, an old
    // in-memory state) migrates to 'live' — the pane keeps its own
    // inner id (cart-perf-diario) so the Diário loader/render pair
    // survive the rename untouched below.
    var tab = st.perfTab || 'curva';
    if (tab === 'diario') tab = 'live';
    st.perfTab = tab;
    // [v2.1.15.5] the LIVE pill's own dot state rides the perf payload
    // (the pill bar renders here; the LIVE panes' 60s refreshes keep
    // it honest via updateLiveDots).
    // [v2.1.15.6] the label rides too (the dot's tooltip names the
    // clock basis — the honest disclosure the reviews asked).
    if (j.b3_open === true || j.b3_open === false) {
      st.b3Open = j.b3_open;
      if (j.b3_label) st.b3Label = j.b3_label;
    }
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
      // [v2.1.15.5] THE DOT — green while the B3 pregão runs, red
      // while closed (the user's ask); the 🔴 emote retires for it.
      pill('live', liveTabDotHtml() + ' LIVE',
        'O patrimônio NO PREGÃO e no ano — sub-abas Anual (o ganho final de cada pregão), Mensal (o acumulado do mês) e Diário (ao vivo, ganho do dia × o mesmo dinheiro em IBOV e S&P 500)') +
      // [v2.2.0] 💸 TAXAS — the fee-drag analyzer's own subtab (the
      // /fees backend shipped at v2.1.15.9; this is the surface the
      // roadmap item was missing).
      pill('taxas', '💸 Taxas',
        'O que suas corretoras custam — taxas por conta e por mês, o custo médio em bps sobre o volume e o impacto no resultado realizado') +
      '</div></div>' +
      '<div id="cart-perf-curva" class="cart-view"' +
        (tab === 'curva' ? '' : ' hidden') + '></div>' +
      '<div id="cart-perf-attr" class="cart-view"' +
        (tab === 'attr' ? '' : ' hidden') + '></div>' +
      '<div id="cart-perf-live" class="cart-view"' +
        (tab === 'live' ? '' : ' hidden') + '></div>' +
      '<div id="cart-perf-taxas" class="cart-view"' +
        (tab === 'taxas' ? '' : ' hidden') + '></div>';
    box.querySelectorAll('[data-perftab]').forEach(function(b) {
      b.addEventListener('click', function() {
        var pt = b.getAttribute('data-perftab');
        if (pt === (st.perfTab || 'curva')) return;
        st.perfTab = pt;
        // [v2.1.15.7] THE SUBTAB REACHES THE URL (the user's ask:
        // "make subtabs 📈 Curva, 🧮 Atribuição — URLs as well"): the
        // view-pill pattern — curva pushes the CANONICAL bare evolucao
        // (the default carries no segment, the same convention the
        // main pill bar uses), atribuição pushes its own segment, LIVE
        // hands off to the LIVE family's own slugs.
        // [v2.1.15.8] mistral F3 — THE LIVE HANDOFF KEEPS THE SUBTAB:
        // the bare 'evolucao-live' push was LOSSY — clicking LIVE while
        // Anual/Mensal was on screen re-mounted the retained subtab,
        // but the URL said Diário, so a reload (or a Forward through
        // that entry) silently discarded the Anual/Mensal selection
        // the user was looking at. The handoff now pushes the LIVE
        // family's CURRENT slug.
        if (st.level && st.level.kind === 'account') {
          var slug = pt === 'attr' ? 'evolucao-atribuicao'
            : (pt === 'taxas' ? 'evolucao-taxas'
            : (pt === 'live'
               ? (st.liveTab === 'anual' ? 'evolucao-live-anual'
                  : (st.liveTab === 'mensal' ? 'evolucao-live-mensal'
                     : 'evolucao-live'))
               : 'evolucao'));
          try {
            history.pushState({ webuiNav: 'self' }, '',
              levelUrl(st.level) + '/' + slug + location.search);
          } catch (err) { /* noop */ }
        }
        loadPerf();
      });
    });
    var curva = $('cart-perf-curva');
    var html = kpiCardsHtml('carteira:evolucao', j.kpis);
    if ((j.curve || {}).labels && j.curve.labels.length > 1) {
      html += '<div class="cart-sec-head"><h3>📈 Patrimônio × CDI × IBOV × S&P 500</h3></div>' +
        '<div class="cart-chart-box"><canvas id="cart-perf-chart" height="120"></canvas></div>';
    }
    html += '<ul class="cart-notes-list">' +
      (j.notes || []).map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
      '</ul>';
    curva.innerHTML = html;
    // the Atribuição/LIVE/Taxas panes load their own payloads; the
    // curva chart mounts only while its pane is the visible one
    // (below).
    if (tab === 'attr') { loadPerfAttr(); return; }
    if (tab === 'live') { mountLiveTab(); return; }
    // [v2.2.0] 💸 Taxas — its own lazy fetch (the attr precedent).
    if (tab === 'taxas') { loadPerfTaxas(); return; }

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
  // ── [v2.2.0] 💸 Taxas — the fee-drag analyzer's subtab ──────────────
  // The /fees backend shipped at v2.1.15.9 (fees_report — the replay
  // engine's own after-fee numbers, never a second reconstruction);
  // this is the missing surface (the roadmap item's "falta a UI").
  // Contract-first: the payload is the generic sections/KPIs contract
  // (table_section + chart_section), so the renderer reuses
  // valKpisHtml + valSectionsHtml + mountValCharts — NO special-
  // purpose table renderer (the .9 review's explicit ask).
  function loadPerfTaxas() {
    var pane = $('cart-perf-taxas');
    if (!pane) return;
    var gen = (st.taxasGen = (st.taxasGen || 0) + 1);
    var wantScope = scopeStr();
    // [v2.2.0.1] openai F1 — destroy the pane's charts BEFORE the
    // innerHTML swap detaches the canvases: the old order (swap first,
    // destroy in the renderer) left every previous visit's Chart.js
    // instance alive with its resize observer + animation frames (the
    // renderer-side destroy stays as the defensive second layer).
    destroyChartsIn(pane);
    pane.innerHTML = '<span class="loading">⏳ Calculando as taxas…</span>';
    api('GET', '/fees?scope=' + encodeURIComponent(wantScope))
      .then(function(res) {
        if (gen !== st.taxasGen || scopeStr() !== wantScope) return;
        renderPerfTaxas(res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' });
      })
      .catch(function(err) {
        if (gen !== st.taxasGen || scopeStr() !== wantScope) return;
        renderPerfTaxas({ _error: 'Erro: ' + err.message });
      });
  }

  function renderPerfTaxas(j) {
    var pane = $('cart-perf-taxas');
    if (!pane) return;
    destroyChartsIn(pane);
    if (j._error) {
      pane.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
      return;
    }
    if (j.empty) {
      var why = j.empty === 'no_users' ? 'nenhum usuário'
        : j.empty === 'no_accounts' ? 'nenhuma conta'
        : 'nenhuma transação';
      pane.innerHTML = '<div class="cart-empty"><h3>💡 Sem dados ainda</h3>' +
        '<p>Este escopo tem ' + esc(why) +
        ' — registre transações com taxas para ver o arrasto.</p></div>';
      return;
    }
    pane._valChartCfgs = {};
    var html = '';
    if (j.scope_label) {
      html += '<div class="cart-scope-label">' + esc(j.scope_label) + '</div>';
    }
    if (j.kpis && j.kpis.length)
      html += PageGrids.kpis('carteira:taxas', j.kpis);
    html += valSectionsHtml(j.sections || [], pane);
    if (j.notes && j.notes.length) {
      html += '<ul class="cart-notes-list">' +
        j.notes.map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
        '</ul>';
    }
    pane.innerHTML = html;
    mountValCharts(pane);
  }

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
    // [v2.2.0.6] the strip rides the page grid now (the ONE KPI card
    // system + the drag/resize/hide grammar); the signed values keep
    // their own green/red spans (the `raw` hatch).
    var attrKpi = function(label, value, tip) {
      return { label: label, value: signedHtml(value),
               tooltip: tip || '', raw: true };
    };
    var html = PageGrids.kpis('carteira:atribuicao', [
      attrKpi('Preço (não realizado)', t.price_br,
        '(Cotação − PM) × quantidade em carteira — o que ainda não foi realizado'),
      attrKpi('Realizado', t.realized_br,
        'O que as vendas já apuraram contra o PM (taxas das vendas incluídas)'),
      attrKpi('Proventos', t.prov_br,
        'O que caiu de dividendos/JCP/rendimentos (JCP já líquido do IRRF)'),
      attrKpi('Taxas (memo)', t.fees_br,
        'Linha de memória — já dentro do PM (compras) e do realizado (vendas); somar de novo seria contar duas vezes'),
      attrKpi('TOTAL', t.total_br,
        'Preço + realizado + proventos — o retorno total do livro')
    ]);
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
  
    // ── [v2.1.15.5] THE LIVE PILL'S OWN DOT ────────────────────────────
  // The user's ask: "LIVE - i think green dot while stock exchange is
  // open and can turn red while its closed". The dot paints from
  // st.b3Open — set by whichever LIVE-family payload answered last
  // (the perf payload when the Evolução view opens, then the Diário /
  // Anual / Mensal panes' own 60s refreshes). Green + pulse = the
  // pregão running; red = closed; gray = no payload yet.
  function liveTabDotHtml() {
    var o = st.b3Open;
    var basis = st.b3Label ? ' — ' + st.b3Label : '';
    if (o === true) {
      return '<span class="live-dot perf-live-dot" role="img" ' +
        'aria-label="Pregão da B3 aberto" ' +
        'title="Pregão da B3 ABERTO agora (horário de Brasília)' + basis +
        ' — o ponto verde pulsa enquanto o pregão corre"></span>';
    }
    if (o === false) {
      return '<span class="live-dot is-closed perf-live-dot" role="img" ' +
        'aria-label="Pregão da B3 fechado" ' +
        'title="Pregão da B3 FECHADO agora (horário de Brasília)' + basis +
        ' — o ponto acende verde na abertura do pregão regular"></span>';
    }
    return '<span class="live-dot is-stale perf-live-dot" role="img" ' +
      'aria-label="Estado do pregão desconhecido" ' +
      'title="Estado do pregão da B3 — aguardando a primeira leitura"></span>';
  }

  function updateLiveDots() {
    var o = st.b3Open;
    var basis = st.b3Label ? ' — ' + st.b3Label : '';
    document.querySelectorAll('.perf-live-dot').forEach(function(el) {
      el.classList.toggle('is-closed', o === false);
      el.classList.toggle('is-stale', o !== true && o !== false);
      if (o === true) {
        el.setAttribute('title', 'Pregão da B3 ABERTO agora (horário ' +
          'de Brasília)' + basis + ' — o ponto verde pulsa enquanto ' +
          'o pregão corre');
      } else if (o === false) {
        el.setAttribute('title', 'Pregão da B3 FECHADO agora (horário ' +
          'de Brasília)' + basis + ' — o ponto acende verde na ' +
          'abertura do pregão regular');
      } else {
        el.setAttribute('title', 'Estado do pregão da B3 — aguardando a ' +
          'primeira leitura');
      }
    });
  }

  // ── [v2.1.15] 📅 Evolução → Diário — the intraday patrimônio walk ────
  // The user's ask: "a chart to follow how carteira evolves intra day
  // and by patrimonio we can calculate and compare with IBOV and
  // SP500". [v2.1.15.1] THE DAILY.PNG REDRAW (the user's ask: "i
  // actually want it to be more like the image i uploaded — bar to
  // Carteira (ganho do dia), stepped area for IBOV and SP500, also
  // remove se aplicado"): the Carteira's day gain wears COLUMNS (the
  // reference's own Ganho bars) and the index twins wear STEPPED
  // AREAS — and the grid measures ONLY the B3 regular session
  // ("should just measure during working hours of the stock market,
  // pointless if the stocks never change value").
  // [v2.1.15.4] the pane grew into the 🔴 LIVE family (Anual - Mensal
  // - Diário, the user's ask) — mountLiveTab builds the sub-pill bar
  // and the three panes; the Diário pane keeps its own inner id so
  // this loader/render pair work unchanged under the new roof.
  function mountLiveTab() {
    var box = $('cart-perf-live');
    if (!box) return;
    if (st.liveHistTimer) {
      clearInterval(st.liveHistTimer);
      st.liveHistTimer = null;
    }
    var sub = st.liveTab || 'diario';
    var pill = function(key, label, tip) {
      return '<button class="cart-pill' + (sub === key ? ' is-active' : '') +
        '" data-livetab="' + key + '" title="' + esc(tip) + '">' + label + '</button>';
    };
    box.innerHTML =
      '<div class="cart-viewbar cart-subviewbar"><div class="cart-pills" role="group" aria-label="LIVE">' +
      pill('anual', '🗓️ Anual',
        'O ganho FINAL de cada pregão do ano — um ponto por pregão, verde/vermelho pelo sinal do dia (fechamentos EOD — fins de semana e feriados não têm ponto)') +
      pill('mensal', '📅 Mensal',
        'O ACUMULADO do mês corrente — a leitura cumulativa do Diário (Carteira, IBOV e S&P 500) para os pregões do mês') +
      // [v2.1.15.5] the emote the user asked to improve ("emote on
      // title can be better") — ⚡ reads the intraday energy the 🔴
      // could not (the LIVE parent keeps the pulse dot).
      pill('diario', '⚡ Diário',
        'O pregão de HOJE ao vivo — ganho do dia em degraus de 15 minutos × o mesmo dinheiro aplicado em IBOV e S&P 500') +
      '</div></div>' +
      '<div id="cart-live-anual" class="cart-view"' +
        (sub === 'anual' ? '' : ' hidden') + '></div>' +
      '<div id="cart-live-mensal" class="cart-view"' +
        (sub === 'mensal' ? '' : ' hidden') + '></div>' +
      '<div id="cart-perf-diario" class="cart-view"' +
        (sub === 'diario' ? '' : ' hidden') + '></div>';
    box.querySelectorAll('[data-livetab]').forEach(function(b) {
      b.addEventListener('click', function() {
        var key = b.getAttribute('data-livetab');
        if (key === (st.liveTab || 'diario')) return;
        st.liveTab = key;
        // [v2.1.15.5] mistral F3 — THE SUBTAB REACHES THE URL: the deep
        // links shipped in v2.1.15.4 but nothing in-page ever produced
        // them (a reload from Anual/Mensal landed on 📈 Curva). The
        // subtab click pushes its own slug, the view-pill pattern.
        if (st.level && st.level.kind === 'account') {
          var slug = key === 'anual' ? 'evolucao-live-anual'
            : (key === 'mensal' ? 'evolucao-live-mensal' : 'evolucao-live');
          try {
            // [v2.1.15.6] F1 (all three reviews) — viewUrl() resolves
            // the eight BASE view ids only, so the compound slug fell
            // through to the bare base URL and a reload from Anual /
            // Mensal landed on Posições (worse than before the push
            // existed). The compound slug IS its own URL segment —
            // push it directly (the parser already knows it).
            history.pushState({ webuiNav: 'self' }, '',
              levelUrl(st.level) + '/' + slug + location.search);
          } catch (err) { /* noop */ }
        }
        mountLiveTab();
      });
    });
    if (sub === 'anual') { loadLiveHistory('anual'); return; }
    if (sub === 'mensal') { loadLiveHistory('mensal'); return; }
    loadPerfDiario();
  }

  // [v2.1.15.4] the Anual/Mensal loader — ONE payload (/live-history
  // serves both series), two panes. The 60s auto-refresh keeps the
  // today-live tail (the last point when the pregão is open) fresh —
  // the same cadence the Diário pane rides.
  function loadLiveHistory(which, force) {
    var pane = $('cart-live-' + which);
    if (!pane) return;
    if (st.liveHistTimer) {
      clearInterval(st.liveHistTimer);
      st.liveHistTimer = null;
    }
    var gen = (st.liveHistGen = (st.liveHistGen || 0) + 1);
    pane.innerHTML = '<span class="loading">⏳ Calculando os ganhos por pregão…</span>';
    // [v2.1.15.5] force=1 bypasses the server's 90s walk memo — the
    // manual 🔄 Atualizar must re-walk (mistral F2's own escape hatch).
    api('GET', '/live-history?scope=' + encodeURIComponent(scopeStr()) +
      (force ? '&force=1' : ''))
      .then(function(res) {
        if (gen !== st.liveHistGen) return;
        renderLiveHistory(which, res.ok ? res.j
          : { _error: (res.j && res.j._error) || 'Erro' });
      })
      .catch(function(err) {
        if (gen !== st.liveHistGen) return;
        renderLiveHistory(which, { _error: 'Erro: ' + err.message });
      });
  }

  function liveHistRetryKit(which) {
    return '<div class="cart-toolbar"><button class="cart-btn" id="cart-livehist-refresh" ' +
      'title="Recarregar agora">🔄 Atualizar</button>' +
      '<span class="muted" style="align-self:center;margin-left:var(--space-3);font-size:12.5px">' +
      'auto-atualiza a cada 60s</span></div>';
  }

  function liveHistArmRetry(which) {
    var rbtn = $('cart-livehist-refresh');
    if (rbtn) rbtn.addEventListener('click', function() { loadLiveHistory(which, true); });
    st.liveHistTimer = setInterval(function() {
      var p = $('cart-live-' + which);
      if (!p || p.hidden || !document.body.contains(p) || p.closest('[hidden]')) {
        if (st.liveHistTimer) clearInterval(st.liveHistTimer);
        st.liveHistTimer = null;
        return;
      }
      loadLiveHistory(which);
    }, 60000);
  }

  function renderLiveHistory(which, j) {
    var pane = $('cart-live-' + which);
    if (!pane) return;
    // [v2.1.15.5] the LIVE pill's own dot re-syncs on every payload
    // (the 60s refresh keeps the open/closed state honest).
    if (j.b3_open === true || j.b3_open === false) {
      st.b3Open = j.b3_open;
      if (j.b3_label) st.b3Label = j.b3_label;
      updateLiveDots();
    }
    if (j._error) {
      pane.innerHTML = '<div class="error">' + esc(j._error) + '</div>' +
        liveHistRetryKit(which);
      liveHistArmRetry(which);
      return;
    }
    if (j.empty) {
      pane.innerHTML = '<div class="cart-empty"><h3>💡 Sem dados ainda</h3>' +
        '<p>Registre transações para acompanhar os ganhos por pregão.</p></div>';
      return;
    }
    if (j.no_data) {
      pane.innerHTML = '<div class="cart-empty"><h3>🗓️ Sem pregões lidos ainda</h3>' +
        '<p>' + esc(j.note || 'Ainda não há fechamentos para o livro neste ano.') + '</p></div>' +
        liveHistRetryKit(which);
      liveHistArmRetry(which);
      return;
    }
    var head = (which === 'anual')
      ? '🗓️ Ganho por pregão — ' + esc(String(j.year || ''))
      : '📅 Acumulado do mês — ' + esc(fmtMonth(j.month_ym || ''));
    // [v2.1.15.6] THE ANUAL RESTORE (the user's call: "restore what
    // you did originally for anual, having multiple areas in this
    // one will just polute the data") — the shared five KPIs (the
    // original v2.1.15.4 set) on the Anual pane; the Mensal pane
    // inserts the twins' year pair after the Mês card, where the
    // three-series family lives ("the other 2 are ok").
    var kpiList = (j.kpis || []).slice();
    if (which === 'mensal' && (j.mensal_kpis || []).length) {
      kpiList = kpiList.slice(0, 2)
        .concat(j.mensal_kpis, kpiList.slice(2));
    }
    var html = kpiCardsHtml('carteira:evolucao-live-' + which, kpiList);
    var series = (which === 'anual') ? (j.year_series || {}) : (j.month_series || {});
    // [v2.1.15.5] openai P3 #5 — ONE point is ONE point: the old
    // `> 1` gate rendered a single-pregão year/month as "no data"
    // (factually wrong — there IS one observation); now a single
    // point renders, with the point radius grown so it reads alone.
    if ((series.labels || []).length >= 1) {
      // [v2.2.0.11] THE COMPANY CHART STYLE (the user's ask: "make
      // charts have style as the company chart — chart name inside the
      // box, clear background, no need for period selection"): the
      // bare .cart-chart-box (the PAGE background bled through it —
      // the "black box" the user reported) retired for the live
      // family; the title rides INSIDE the .chart-section card (the
      // same .chart-header/.reg-title contract the company + macro
      // charts own), the box wearing the card surface. No range bar —
      // the pane owns its window (the year/the month).
      html += '<div class="chart-section live-chart-section">' +
        '<div class="chart-header"><div class="reg-title">' + head + '</div></div>' +
        '<div class="chart-container live-chart-container"><canvas id="cart-live-' + which + '-chart" height="225"></canvas></div>' +
        '</div>';
    } else {
      html += '<div class="cart-empty"><p>' +
        (which === 'anual'
          ? 'Ainda não há pregões lidos neste ano.'
          : 'O mês ainda não tem pregões com leitura.') +
        '</p></div>';
    }
    // [v2.1.15.6] the twin-specific notes ride the Mensal pane only
    // (the Anual chart no longer draws the gêmeas — a dead-twin note
    // there would name a curve the pane doesn't carry).
    var noteList = (j.notes || []).concat(
      which === 'mensal' ? (j.mensal_notes || []) : []);
    html += '<ul class="cart-notes-list">' +
      noteList.map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
      '</ul>';
    html += liveHistRetryKit(which);
    pane.innerHTML = html;
    liveHistArmRetry(which);

    var cv = $('cart-live-' + which + '-chart');
    if (!cv || typeof Chart === 'undefined' || !series.labels) return;
    if (cv._chart) { cv._chart.destroy(); cv._chart = null; }
    var th = chartTheme();
    var GOLD = '#d97706';
    var GREEN = '#16a34a';
    var RED = '#dc2626';
    var SP_BLUE = '#3b82f6';
    var labels = series.labels.map(function(iso) { return fmtDate(iso); });
    // [v2.1.15.6] THE ANUAL RESTORE (the user's call: "restore what
    // you did originally for anual, having multiple areas in this
    // one will just polute the data"): ANUAL is ONE BAR per pregão
    // again — green/red by the day's sign, the Carteira alone (the
    // original v2.1.15.4 read; the gêmeas stay on Mensal/Diário —
    // "the other 2 are ok, for now"). MENSAL keeps the three-series
    // cumulative family (the user's "with all 3 Carteira, IBOV and
    // SP500").
    var ds;
    if (which === 'anual') {
      ds = [{
        label: 'Ganho do dia (R$)', data: series.gain || [],
        type: 'bar',
        backgroundColor: (series.gain || []).map(function(v) {
          return v > 0 ? 'rgba(22,163,74,0.75)'
            : (v < 0 ? 'rgba(220,38,38,0.75)'
                     : 'rgba(120,120,120,0.6)');
        }),
        borderColor: (series.gain || []).map(function(v) {
          return v > 0 ? GREEN : (v < 0 ? RED : '#787878');
        }),
        borderWidth: 1, borderRadius: 2, maxBarThickness: 14,
        yAxisID: 'y', order: 0, spanGaps: true,
      }];
    } else {
      // [v2.1.15.5] THE THREE-SERIES FAMILY (the user's ask: "Mensal
      // ... with all 3 Carteira, IBOV and SP500") — the carteira in
      // the GOLD stepped area, the IBOV/S&P 500 applied twins in the
      // green/blue ones. A dead twin (no closes) rides no dataset
      // (the notes name it).
      var pr = (series.labels || []).length < 3 ? 3 : 0;
      function liveAreaDs(label, data, color, fillRgba) {
        return {
          label: label, data: data || [],
          type: 'line', borderColor: color, backgroundColor: fillRgba,
          borderWidth: 2, pointRadius: pr, pointHoverRadius: 4,
          stepped: true, fill: true, spanGaps: true,
          yAxisID: 'y', order: 0,
        };
      }
      ds = [];
      ds.push(liveAreaDs('Carteira — acumulado (R$)', series.cum,
                         GOLD, 'rgba(217,119,6,0.16)'));
      if (j.ibov_ok) {
        ds.push(liveAreaDs('IBOV (acumulado)', series.ibov_cum,
                           GREEN, 'rgba(22,163,74,0.16)'));
      }
      if (j.sp_ok) {
        ds.push(liveAreaDs('S&P 500 (acumulado)', series.sp_cum,
                           SP_BLUE, 'rgba(59,130,246,0.16)'));
      }
    }
    cv._chart = new Chart(cv, {
      type: 'bar',
      data: { labels: labels, datasets: ds },
      options: {
        responsive: true, maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          // [v2.2.0.10] THE ANUAL LEGEND RETIRED (the user's ask: the
          // Ganho por pregão chart carries ONE item — "ganho do dia" —
          // so the legend names nothing a bar color doesn't); the
          // Mensal chart KEEPS its legend (the three-series family
          // needs the color key).
          legend: { display: which !== 'anual',
                    labels: { color: th.text } },
          tooltip: {
            callbacks: {
              title: function(items) {
                var i = items[0].dataIndex;
                return i < series.labels.length ? fmtDate(series.labels[i])
                                                : items[0].label;
              },
              label: function(item) {
                return item.dataset.label + ': ' + fmtBRL(item.parsed.y);
              },
            },
          },
        },
        scales: {
          x: { stacked: false,
               ticks: { color: th.text, maxTicksLimit: 14 },
               grid: { display: false } },
          y: { ticks: { color: th.text,
                        callback: function(v) { return fmtCompact(v); } },
               grid: { color: th.grid } },
        },
      },
    });
  }

  function loadPerfDiario() {
    var pane = $('cart-perf-diario');
    if (!pane) return;
    if (st.perfDiarioTimer) {
      clearInterval(st.perfDiarioTimer);
      st.perfDiarioTimer = null;
    }
    var gen = (st.perfDiarioGen = (st.perfDiarioGen || 0) + 1);
    pane.innerHTML = '<span class="loading">⏳ Buscando cotações ao vivo…</span>';
    api('GET', '/intraday?scope=' + encodeURIComponent(scopeStr()))
      .then(function(res) {
        if (gen !== st.perfDiarioGen) return;
        renderPerfDiario(res.ok ? res.j : { _error: (res.j && res.j._error) || 'Erro' });
      })
      .catch(function(err) {
        if (gen !== st.perfDiarioGen) return;
        renderPerfDiario({ _error: 'Erro: ' + err.message });
      });
  }

  // [v2.1.15.1] F4 (openai P2) — the refresh toolbar + the 60s timer
  // ride EVERY retryable state (the old flow installed them after the
  // early returns, so a no_live pane — exactly the state that needs
  // the retry — never armed them; the user had to navigate away to
  // recover). One builder, wired by every path that can recover.
  function diarioRetryKit() {
    return '<div class="cart-toolbar"><button class="cart-btn" id="cart-diario-refresh" ' +
      'title="Recarregar as cotações agora">🔄 Atualizar</button>' +
      '<span class="muted" style="align-self:center;margin-left:var(--space-3);font-size:12.5px">' +
      'auto-atualiza a cada 60s</span></div>';
  }

  function diarioArmRetry() {
    var rbtn = $('cart-diario-refresh');
    if (rbtn) rbtn.addEventListener('click', loadPerfDiario);
    // the auto-refresh: 60s while the pane stays mounted (any re-render
    // or tab switch clears st.perfDiarioTimer — loadPerf's own first
    // statement). [v2.1.15.4] the pane is NESTED under the 🔴 LIVE tab
    // now — a hidden ANCESTOR (the live pane or the perf view) pauses
    // the refresh too, not just the pane's own hidden flag.
    st.perfDiarioTimer = setInterval(function() {
      var p = $('cart-perf-diario');
      if (!p || p.hidden || !document.body.contains(p) || p.closest('[hidden]')) {
        if (st.perfDiarioTimer) clearInterval(st.perfDiarioTimer);
        st.perfDiarioTimer = null;
        return;
      }
      loadPerfDiario();
    }, 60000);
  }

  function renderPerfDiario(j) {
    var pane = $('cart-perf-diario');
    if (!pane) return;
    // [v2.1.15.5] the LIVE pill's own dot re-syncs (the Diário's 60s
    // refresh keeps the open/closed state honest).
    if (j.b3_open === true || j.b3_open === false) {
      st.b3Open = j.b3_open;
      if (j.b3_label) st.b3Label = j.b3_label;
      updateLiveDots();
    }
    if (j._error) {
      // [v2.1.15.1] a transient API error is RETRYABLE — the toolbar
      // + the 60s timer ride it too.
      pane.innerHTML = '<div class="error">' + esc(j._error) + '</div>' +
        diarioRetryKit();
      diarioArmRetry();
      return;
    }
    if (j.empty) {
      pane.innerHTML = '<div class="cart-empty"><h3>💡 Sem dados ainda</h3>' +
        '<p>Registre transações para acompanhar a evolução intradiária.</p></div>';
      return;
    }
    if (j.no_live || j.no_baseline || j.no_session) {
      // [v2.1.15.2] F3 (openai) — no_baseline is NOT an outage: Yahoo
      // answered but no paper carried a previous close (or all landed on
      // another session). It gets its own honest heading + the SAME retry
      // kit (a missing baseline can resolve when Yahoo publishes the
      // previous close; an outage resolves when the chain recovers).
      // [v2.1.15.3] F4 (openai) — no_session: the book answered but NO
      // series carried the session DATE (unverifiable pairing) — the
      // fail-closed state, still retryable.
      // [v2.1.15.4] deepseek 2 — the fail-closed states keep their
      // session-INDEPENDENT KPIs ("Valor agora" needs no baseline):
      // the value read rides above the note instead of blanking the
      // whole pane.
      var nbHead = j.no_baseline
        ? '📊 Sem linha de base para o dia'
        : (j.no_session
          ? '🗓️ Sessão não verificável'
          : '📡 Cotação ao vivo indisponível');
      pane.innerHTML = ((j.kpis || []).length ? kpiCardsHtml('carteira:diario', j.kpis) : '') +
        '<div class="cart-empty"><h3>' + nbHead + '</h3>' +
        '<p>' + esc(j.note || 'A série intradiária não respondeu agora.') + '</p></div>' +
        diarioRetryKit();
      diarioArmRetry();
      return;
    }
    var html = kpiCardsHtml('carteira:diario', j.kpis);
    if (j.session_date) {
      html += '<p class="cart-note-line">Pregão de ' + esc(fmtDate(j.session_date)) +
        ' · cotações ao vivo, barras de 15 minutos · pregão da B3 (' +
        esc(j.session_label || '10:00–17:00') + ').</p>';
    }
    if (((j.chart || {}).labels || []).length > 1) {
      // [v2.1.15.5] the emote the user asked to improve — ⚡ reads
      // the intraday energy (the 🔴 retires with the LIVE dot).
      // [v2.2.0.11] the company chart style — title inside the card,
      // the card surface behind it (the bare box bled the page bg).
      html += '<div class="chart-section live-chart-section">' +
        '<div class="chart-header"><div class="reg-title">⚡ Ganho do dia — carteira × IBOV × S&P 500</div></div>' +
        '<div class="chart-container live-chart-container"><canvas id="cart-perf-diario-chart" height="210"></canvas></div>' +
        '</div>';
    }
    html += '<ul class="cart-notes-list">' +
      (j.notes || []).map(function(n) { return '<li>ℹ️ ' + esc(n) + '</li>'; }).join('') +
      '</ul>';
    html += diarioRetryKit();
    pane.innerHTML = html;
    diarioArmRetry();

    var cv = $('cart-perf-diario-chart');
    if (!cv || typeof Chart === 'undefined' || !j.chart) return;
    if (cv._chart) { cv._chart.destroy(); cv._chart = null; }
    var th = chartTheme();
    var labels = j.chart.labels || [];
    // [v2.1.15.1] THE DAILY.PNG PALETTE — the index twins wear STEPPED
    // AREAS (IBOV green, S&P 500 the light-blue the user picked in the
    // last round).
    // [v2.1.15.4] THE CARTEIRA IS A STEPPED AREA TOO (the user's ask:
    // "make carteira (ganho do dia) stteped area like the others") —
    // the gold COLUMNS + the amber cumulative LINE are RETIRED; one
    // gold stepped area reads the ganho-do-dia grid in the family
    // style. The flat twin ("aguarda abertura") keeps its dashed
    // border; the label itself names the state.
    var GOLD = '#d97706';
    var SP_BLUE = '#3b82f6';
    var ds = (j.chart.datasets || []).map(function(d) {
      if (d.main) {
        // the carteira — the gold stepped area (the day gain per
        // 15-minute sample; the label already says "ganho do dia").
        return { label: d.label || '', data: d.data || [],
                 type: 'line', borderColor: GOLD,
                 backgroundColor: 'rgba(217,119,6,0.20)',
                 borderWidth: 2.5, pointRadius: 0, pointHoverRadius: 5,
                 stepped: true, fill: true, spanGaps: true,
                 yAxisID: 'y', order: 0 };
      }
      if (d.step) {
        var isSp = /S&P/.test(d.label || '');
        // [v2.1.15.3] the FLAT twin ("aguarda abertura") — the area is
        // on the chart but carries no bar of today's session: a DASHED
        // border + a lighter fill so it reads "present but waiting",
        // never as today's moves.
        return { label: d.label || '', data: d.data || [],
                 type: 'line',
                 borderColor: isSp ? SP_BLUE : '#16a34a',
                 backgroundColor: isSp ? 'rgba(59,130,246,0.16)'
                                       : 'rgba(22,163,74,0.16)',
                 borderWidth: 2, pointRadius: 0, pointHoverRadius: 4,
                 stepped: true, fill: true, spanGaps: true,
                 borderDash: d.flat ? [6, 5] : undefined,
                 yAxisID: 'y', order: isSp ? 2 : 1 };
      }
      // a legacy/unknown dataset rides a plain line
      return { label: d.label || '', data: d.data || [],
               borderColor: '#f59e0b', backgroundColor: '#f59e0b',
               borderWidth: 1.5, pointRadius: 0, pointHoverRadius: 4,
               tension: 0.25, fill: false, spanGaps: true,
               yAxisID: 'y', order: 4 };
    });
    cv._chart = new Chart(cv, {
      type: 'bar',
      data: { labels: labels, datasets: ds },
      options: {
        responsive: true, maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          // [v2.1.15.3] THE LEGEND ORDER (the user's ask: "make legend
          // in this order") — Chart.js lists the legend from
          // _sortedMetasets (sorted by ``order``, the DRAW stacking),
          // which could read the legend differently from the payload's
          // own. Sorting the legend items by their ORIGINAL dataset
          // index restores the payload's order: Carteira (ganho do
          // dia) → IBOV → S&P 500 ([v2.1.15.4] the acumulado twin is
          // retired — one gold stepped area reads the day gain).
          legend: {
            labels: {
              color: th.text,
              sort: function(a, b) {
                return (a.datasetIndex || 0) - (b.datasetIndex || 0);
              },
            },
          },
          tooltip: {
            callbacks: {
              label: function(item) {
                return item.dataset.label + ': ' + fmtBRL(item.parsed.y);
              },
            },
          },
        },
        scales: {
          x: { stacked: false,
               ticks: { color: th.text, maxTicksLimit: 14 },
               grid: { display: false } },
          // ONE R$ axis — the columns and both stepped areas read the
          // same ganho-do-dia basis (the daily.png's dual axes served
          // its patrimônio curves; ours has none).
          y: { ticks: { color: th.text,
                        callback: function(v) { return fmtCompact(v); } },
               grid: { color: th.grid } },
        },
      },
    });
  }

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
    // [v2.1.15.1] the 🎯 Meta pane is retired with the feature (the
    // user's call) — a stale in-memory tab selection falls back to
    // the default pane instead of an empty mount.
    if (tab === 'meta') tab = 'setor';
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
    var html = kpiCardsHtml('carteira:alocacao', kpis);
    if (j.quotes_note) html += '<div class="home-note">' + esc(j.quotes_note) + '</div>';
    // [v2.0.13] the short-only book's honest line (deepseek 1): the
    // KPIs show the short exposure while both rings stay empty — the
    // note names the reason.
    if (j.short_note) html += '<div class="home-note">' + esc(j.short_note) + '</div>';
    // [v2.1.14] qwen D (gross-exposure labeling): a mixed long-short
    // book's percentages read over the LONG base — the note names the
    // basis AND the gross/net reads beside it, so "33% VALE3" on a
    // −100% drag position stops reading wrong.
    if (j.donut_basis) html += '<div class="home-note">' + esc(j.donut_basis) + '</div>';
    html += '<div class="cart-viewbar cart-subviewbar"><div class="cart-pills" role="group" aria-label="Alocação">' +
      pill('setor', '🏭 Por setor',
        'O peso de cada setor (B3) no patrimônio — donut + tabela') +
      pill('ativo', '🎯 Por ativo',
        'O peso de cada ticker — donut + tabela') +
      pill('liq', '💧 Liquidez / prazo de saída',
        'Cada posição como % do volume negociado + os dias para sair') +
      // [v2.2.0.2] the INDICES read (roadmap, registered v2.1.15.9 —
      // "am I really diversified?"): how much of the book rides each
      // index, the shared holdings and the membership changes.
      (j.indices ? pill('idx', '🗺️ Índices',
        'Quanto do livro anda em cada índice (IBOV/SMLL), os compartilhados e as mudanças de composição') : '') +
      '</div></div>';
    // the panes — only the ACTIVE one gets its content (a hidden
    // canvas can't size itself; the switch re-renders through
    // loadAlloc). [v2.1.15.1] the 🎯 Meta pane left with the feature
    // (the user's call: "retry to add in another way someother day").
    html += '<div id="cart-alloc-setor" class="cart-view"' +
        (tab === 'setor' ? '' : ' hidden') + '></div>' +
      '<div id="cart-alloc-ativo" class="cart-view"' +
        (tab === 'ativo' ? '' : ' hidden') + '></div>' +
      '<div id="cart-alloc-liq" class="cart-view"' +
        (tab === 'liq' ? '' : ' hidden') + '></div>' +
      (j.indices ? '<div id="cart-alloc-idx" class="cart-view"' +
        (tab === 'idx' ? '' : ' hidden') + '></div>' : '');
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
    // [v2.2.0.2] THE INDICES PANE (roadmap, registered v2.1.15.9):
    // how much of the book rides each index, the shared holdings, the
    // unindexed rest + the membership changes between snapshots.
    if (tab === 'idx' && j.indices) {
      // [v2.2.0.3] honest degradation (openai F1/F3 + minimax #2 +
      // mistral F2/S4): an index the source cannot answer renders
      // "fonte sem resposta" instead of a 0,0% row; the
      // shared/unindexed notes only run when BOTH answered; the
      // partial-base disclosure names the incomplete-quote case; the
      // notes container is a proper <ul> (the old <div> of <li>s
      // closed with a stray </ul>).
      var idxUnavailable = (j.indices.rows || []).filter(function(r) {
        return r.disponivel === false;
      }).length;
      var ih = '<div class="cart-sec-head"><h3>🗺️ Exposição por índice</h3></div>' +
        '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
        '<th>Índice</th><th>Papéis do livro</th>' +
        '<th class="th-num">Valor</th><th class="th-num">% do livro</th>' +
        '<th>Mudanças de composição</th></tr></thead><tbody>' +
        (j.indices.rows || []).map(function(r) {
          if (r.disponivel === false) {
            return '<tr><td class="cart-name">' + valEsc(r.index) + '</td>' +
              '<td class="cart-name" colspan="4">' +
              '<span class="val-warn">fonte sem resposta — sincronize o 🔄 b3-index</span>' +
              '</td></tr>';
          }
          return '<tr><td class="cart-name">' + valEsc(r.index) + '</td>' +
            '<td class="cart-name">' + valEsc(r.tickers_br) + '</td>' +
            '<td class="val-val">' + valNumHtml(r.value_br) + '</td>' +
            '<td class="val-val">' + (r.pct_br ? valNumHtml(r.pct_br) : '—') + '</td>' +
            '<td class="cart-name">' +
              ((r.changes || []).length
                ? r.changes.map(function(c) {
                    return '<span class="' +
                      (c.charAt(0) === '+' ? 'val-pos' : 'val-neg') +
                      '">' + valEsc(c) + '</span>';
                  }).join(' ')
                : '<span class="muted">—</span>') +
            '</td></tr>';
        }).join('') + '</tbody></table></div>' +
        '<ul class="cart-notes-list">' +
          '<li>ℹ️ Os papéis que estão em MAIS DE UM índice ' +
          'contam em ambos — ' +
          (j.indices.shared && j.indices.shared.tickers.length
            ? 'compartilhados: <b>' +
              j.indices.shared.tickers.map(function(t) { return valEsc(t); })
                .join(', ') + '</b> (' + valEsc(j.indices.shared.value_br || 'R$ 0,00') + ')'
            : 'nenhum') +
          '.</li>' +
          (j.indices.unindexed && j.indices.unindexed.tickers.length
            ? '<li>⚠️ Fora dos índices: <b>' +
              j.indices.unindexed.tickers.map(function(t) { return valEsc(t); })
                .join(', ') + '</b> (' + valEsc(j.indices.unindexed.value_br || 'R$ 0,00') +
              (j.indices.unindexed.pct_br
                ? ' · ' + valEsc(j.indices.unindexed.pct_br) + ' do livro' : '') +
              ') — o peso que NENHUM índice carrega.</li>'
            : '') +
          (idxUnavailable
            ? '<li>⚠️ Composição indisponível para ' + idxUnavailable +
              (idxUnavailable > 1 ? ' índices' : ' índice') +
              ' — a leitura "fora dos índices" fica pendente até a próxima ' +
              'sincronização do b3-index.</li>'
            : '') +
          (j.indices.partial_base
            ? '<li>⚠️ Cotações incompletas: os percentuais usam a base ' +
              'AVALIADA do livro (papéis sem cotação de fora).</li>'
            : '') +
          '<li>ℹ️ Base: patrimônio long (as mesmas posições dos donuts); ' +
          'a composição vem do último snapshot do b3-index.</li></ul>';
      return ih;
    }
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
    // [v2.2.0.2] THE THESIS BLOCK (the roadmap item: "your investment
    // thesis lives next to the position — not in a separate file"):
    // the note + target price + the distance to target %, with the ✏️
    // writing both (prompt-based, the ⭐ Alvo cell's own pattern).
    if (j.thesis) {
      var th = j.thesis;
      var distHtml = th.target_dist_pct
        ? ' <span class="' + (parseFloat(String(th.target_dist_pct)
            .replace('%', '').replace(',', '.')) >= 0
            ? 'val-neg' : 'val-pos') + '" title="Distância até o alvo da tese — verde quando ainda há desconto para COMPRAR">' +
          valEsc(th.target_dist_pct) + '</span>'
        : '';
      html += '<div class="cart-sec-head"><h4>📓 Tese do investimento' +
        '<button class="cart-icon-btn" data-thesis-edit="1" ' +
        'title="✏️ Editar a tese (nota + preço-alvo)">✏️</button></h4></div>' +
        '<div class="thesis-box">' +
        '<div class="thesis-note">' +
          (th.note ? esc(th.note) : '<span class="muted">Sem nota — o ✏️ escreve a tese desta posição.</span>') +
        '</div>' +
        '<div class="thesis-target">🎯 Alvo da tese: <b>' +
          (th.target_br ? 'R$ ' + esc(th.target_br) : '—') + '</b>' +
          distHtml + '</div></div>';
    }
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
    // [v2.2.0.2] the thesis ✏️ — two prompts (note + target), one
    // POST /thesis, then the drawer refetches itself.
    var tBtn = drawer.querySelector('[data-thesis-edit]');
    if (tBtn) tBtn.addEventListener('click', function() {
      var t = j.thesis || {};
      var note = window.prompt('📓 A tese de ' + j.ticker +
        ' (texto livre — vazio apaga):', t.note || '');
      if (note === null) return;
      var target = window.prompt('🎯 Preço-alvo da tese de ' + j.ticker +
        ' (R$ — vazio/0 remove):',
        t.target ? String(t.target).replace('.', ',') : '');
      if (target === null) return;
      api('POST', '/thesis', { ticker: j.ticker, note: note,
                               target: target })
        .then(function(res) {
          if (!res.ok || (res.j && res.j._error)) {
            var e = (res.j && (res.j._error ||
              (res.j.errors && (res.j.errors.target ||
                                res.j.errors.ticker)))) || 'Erro.';
            alert(String(e));
            return;
          }
          openPositionDetail(j.ticker);
        })
        .catch(function(err) { alert('Erro: ' + err.message); });
    });
  }

  function closeDrawer() {
    var drawer = $('cart-drawer');
    if (!drawer) return;
    drawer.classList.remove('open');
    drawer.hidden = true;
    st.drawerTicker = null;            // [v1.22.4] stop post-edit refreshes
  }

  // ── 🧪 what-if simulator (roadmap 6) ──────────────────────────────────
  // [v2.2.0.12] THE PANEL TAKE (the user's asks: “make simular open on
  // right side bar”, “store the operations untill we push a new button
  // clear, or delete the operation (needs to add ❌ to delete
  // operation)”, “if we dont set price it will keep calculating from
  // current live prices (with fallback if needed)”) — the old modal
  // retired into the side panel's sim section (the same migration ➕
  // Movimentação and ➕ Transação rode): the form/results/msg ids ride
  // the section, the rows PERSIST in st.simRows (the boot's own
  // state) until the 🧹 Limpar button or the per-row ❌, and an EMPTY
  // price rides null — the server resolves it from the CURRENT quote
  // at run time (live first, the last synced close as the fallback),
  // so every run reads the freshest price without typing it.
  // [v2.2.1.1] THE CURRENT SIM SCOPE — the per-scope swap's own
  // fence (a level switch — conta/usuário/todas — swaps the rows AND
  // the last SAVED RESULT; the whole simulator state is the scope's).
  var _simCurScope = null;

  function renderSimSection() {
    // [v2.2.1.1] THE PER-SCOPE SWAP (the user's ask: "not only the
    // operations, but the calculations per account are saved kept")
    // — every scope ("all" · "user:{id}" · "account:{id}") keeps its
    // OWN rows and its last result in the SHARED cartSimState store;
    // the first render loads the current scope's slot and a level
    // switch swaps it (the saved result restores with it, the F2
    // re-arm below re-arms the cadence off the restored auto set).
    var sc = scopeStr();
    if (_simCurScope !== sc || !st.simRows) {
      _simCurScope = sc;
      stopSimLive();
      bumpSimGen();
      var slot = _cartSimGet(sc);
      st.simRows = slot.rows;
      st.simAuto = (slot.result && slot.result.auto_tickers) || null;
      var resR = $('cart-sim-results');
      if (resR) {
        resR.innerHTML = '';
        if (slot.result) renderSimResults(slot.result);
      }
    }
    renderSimForm();
    // [v2.2.1.0] F2 (mistral, the v2.2.0.13 review) — THE RE-OPEN
    // RE-ARMS THE CADENCE: a panel close let the armed 30s timer
    // fire with the drawer shut (a no-op that killed it), and the
    // re-open twin only re-rendered the form — the standing read
    // froze while the 🔄 note kept promising the market follow. Now
    // the section's own render re-arms when a standing auto-priced
    // read exists (the run's own auto set, st.simAuto).
    if (st.simAuto && st.simAuto.length) {
      var res0 = $('cart-sim-results');
      if (res0 && res0.innerHTML.trim()) {
        armSimLive({ auto_tickers: st.simAuto });
      }
    }
  }

  function renderSimForm() {
    var box = $('cart-sim-form');
    if (!box) return;
    // The ativo options: the account level's OWN positions when the
    // book is on screen, else the cadastro's tickers (the users/user
    // levels' whole-directory read) — the simulator runs on any
    // scope, the select just offers what that scope holds.
    var held = ((st.pos && st.pos.positions) || []).map(function(p) {
      return p.ticker;
    });
    if (!held.length) {
      held = (st.tickers || []).map(function(t) { return t.ticker; });
    }
    // [v2.2.0.13] opts became a FUNCTION (sel) — each row's option
    // list carries its own selected flag (the ativo survives every
    // re-render; see the row template below).
    var opts = function(sel) {
      return held.map(function(tk) {
        return '<option value="' + esc(tk) + '"' +
          (sel ? sel(tk) : '') + '>' + esc(tk) + '</option>';
      }).join('');
    };
    var scopeLabel = st.level.kind === 'account'
      ? 'esta conta' : (st.level.kind === 'user' ? 'as contas deste usuário' : 'todas as contas');
    box.innerHTML = (st.simRows.length
        ? st.simRows.map(function(r, i) {
      return '<div class="cart-sim-row">' +
        '<select class="cart-select" data-si="' + i + '" data-sf="ticker" aria-label="Ativo">' +
          '<option value="">— ativo —</option>' +
          // [v2.2.0.13] THE SELECTION SURVIVES THE RE-RENDER (the
          // user's report: "everytime i hit ➕ Operação, selection box
          // desselect the ativo, after simulate, the ativos are not
          // saved on selection boxes") — the option now carries its
          // own selected flag from st.simRows (the type select always
          // did; the ticker one never did, so every re-render — ➕,
          // ❌, 🧹-less edits — reset it to "— ativo —").
          opts(function(tk) {
            return tk === r.ticker ? ' selected' : '';
          }) + '</select>' +
        '<select class="cart-select" data-si="' + i + '" data-sf="type" aria-label="Operação">' +
          '<option value="sell"' + (r.type === 'sell' ? ' selected' : '') + '>❌ Vender</option>' +
          '<option value="buy"' + (r.type === 'buy' ? ' selected' : '') + '>✅ Comprar</option>' +
        '</select>' +
        '<input type="text" inputmode="decimal" placeholder="Qtd" data-si="' + i +
          '" data-sf="qty" value="' + esc(r.qty) + '" aria-label="Quantidade">' +
        '<span class="muted">@</span>' +
        // [v2.2.0.12] the price is OPTIONAL now — empty = the current
        // quote at run time (the hint below says so).
        '<input type="text" inputmode="decimal" placeholder="atual" data-si="' + i +
          '" data-sf="price" value="' + esc(r.price) + '" aria-label="Preço (vazio = cotação atual)">' +
        // [v2.2.0.12] 🚫 deletes ONE operation (the user's ask) — the
        // old ✖ could not delete the LAST row (the modal needed one);
        // the panel can empty the whole list (the run button owns the
        // empty case).
        // [v2.2.0.13] THE ❌ SITS AFTER, TO THE RIGHT (the user's
        // report: "the x to cancel the operation is below the
        // operation that added, place it after, to the right of it
        // instead") — the row is nowrap now and the button owns
        // margin-left:auto (the CSS twin), so it never wraps under.
        // [v2.2.1.3] ❌ → 🚫 (the user's ask — the prohibition sign
        // reads as "cancel/remove this operation", never as an error
        // state).
        '<button class="cart-icon-btn cart-sim-del" data-sdel="' + i +
          '" title="🚫 Remover esta operação">🚫</button>' +
        '</div>';
    }).join('')
        : '<p class="cart-muted">Nenhuma operação — adicione a primeira abaixo.</p>') +
    '<div class="cart-sim-actions">' +
      '<button class="cart-btn" id="cart-sim-add">➕ Operação</button>' +
      // [v2.2.0.12] 🧹 LIMPAR — the ONE button that clears the stored
      // operations (the user's ask: "store the operations untill we
      // push a new button clear").
      '<button class="cart-btn" id="cart-sim-clear" title="Remover todas as operações">🧹 Limpar</button>' +
      '<button class="cart-btn primary" id="cart-sim-run">🧪 Simular</button></div>' +
    '<p class="cart-note-line">💡 Escopo: ' + esc(scopeLabel) + ' · preço vazio = a cotação ATUAL no momento de simular (ao vivo com fallback no último fechamento) · nada é gravado.</p>';

    box.querySelectorAll('[data-sf]').forEach(function(el) {
      el.addEventListener('input', function() {
        var i = parseInt(el.getAttribute('data-si'), 10);
        var f = el.getAttribute('data-sf');
        st.simRows[i][f] = el.value;
        _cartSimSave();
      });
      el.addEventListener('change', function() {
        var i = parseInt(el.getAttribute('data-si'), 10);
        var f = el.getAttribute('data-sf');
        st.simRows[i][f] = el.value;
        _cartSimSave();
      });
    });
    box.querySelectorAll('[data-sdel]').forEach(function(b) {
      b.addEventListener('click', function() {
        st.simRows.splice(parseInt(b.getAttribute('data-sdel'), 10), 1);
        // [v2.2.0.13] the row's death invalidates the standing read
        // (the generation fence below drops any in-flight answer).
        stopSimLive();
        bumpSimGen();
        // [v2.2.1.1] the row's death drops the scope's SAVED RESULT
        // too (a stale calculation must never restore over a
        // different set of operations).
        st.simAuto = null;
        _cartSimSave(true);
        renderSimForm();
      });
    });
    var addB = box.querySelector('#cart-sim-add');
    if (addB) addB.addEventListener('click', function() {
      // [v2.2.1.2] THE 20-ROW CAP AT THE ADD (openai #4 — the ➕ could
      // push a 21st row into the live list; the persist fence truncated
      // the stored copy, so a 21st operation ran but never saved).
      if ((st.simRows || []).length >= 20) {
        var msgCap = $('cart-sim-msg');
        if (msgCap) msgCap.textContent =
          'Limite de 20 operações por simulação.';
        return;
      }
      st.simRows.push({ ticker: '', type: 'sell', qty: '', price: '' });
      _cartSimSave();
      renderSimForm();
    });
    var clearB = box.querySelector('#cart-sim-clear');
    if (clearB) clearB.addEventListener('click', function() {
      st.simRows = [];
      var res = $('cart-sim-results');
      if (res) res.innerHTML = '';
      var msg = $('cart-sim-msg');
      if (msg) msg.textContent = '';
      // [v2.2.0.13] openai P2 (the v2.2.0.12 review) — 🧹 LIMPAR
      // INVALIDATES the in-flight read: the response's .then used to
      // restore the cleared results after the fact (and a scope
      // switch could paint another account's answer); the generation
      // counter below makes every late answer a no-op, and the live
      // cadence stops with it.
      stopSimLive();
      bumpSimGen();
      // [v2.2.1.0] the cleared read also drops the auto set (the
      // F2 re-arm must not resurrect a dead cadence).
      st.simAuto = null;
      _cartSimSave(true);
      renderSimForm();
    });
    var runB = box.querySelector('#cart-sim-run');
    if (runB) runB.addEventListener('click', runSim);
  }

  // [v2.2.1.0] THE ROWS' OWN PERSISTENCE (the user's ask: "the
  // simulation is supposed to keep saved untill cleared, etc") —
  // [v2.2.1.1] the rows now persist into the CURRENT SCOPE's slot of
  // the SHARED cartSimState store (per-account: the user's ask "not
  // only the operations, but the calculations per account are saved
  // kept"); the slot's last saved result rides along until a
  // structural change drops it (the 🧹/❌ below) or a fresh run
  // replaces it (runSim below).
  function _cartSimSave(dropResult) {
    if (!st.simRows) return;
    var sc = _simCurScope || scopeStr();
    if (dropResult) {
      _cartSimSet(sc, st.simRows, null);
    } else {
      _cartSimSet(sc, st.simRows, undefined, true);
    }
  }

  // [v2.2.0.13] THE SIMULATION GENERATION FENCE + THE LIVE CADENCE —
  // two shared pieces for the panel's sim and every future sim host
  // (openai P2 + the user's ask: "as i didnt set price, i want it to
  // continue updating prices for the ativos"):
  //  · _simGen — every run/clear/row-delete/scope-switch increments
  //    it; a response renders ONLY when its captured generation and
  //    scope still match (a late answer after 🧹 Limpar or an
  //    account switch is a silent no-op, never a resurrection).
  //  · the live cadence — a result whose trades read the CURRENT
  //    quote (empty price) re-runs SILENTLY every 30s while the sim
  //    section is the open one, so the standing simulation follows
  //    the market until the user pins a price or clears it.
  var _simGen = 0;
  var _simScopeStr = '';

  function bumpSimGen() {
    _simGen++;
    return _simGen;
  }
  // [v2.2.1.4] THE SHARED FENCE HOOKS — the cross-tab storage listener
  // (the cartSimState store's own) calls these on another tab's
  // write: this host's pending answers die with the generation bump
  // and the cadence timer cancels (openai #8C — the reload was cache
  // invalidation, never a fence, before).
  // [v2.2.1.5] the cadence stop is the SHARED coordinator's (one
  // timer per store slot — every scope's standing read dies with the
  // store write, not just this host's own).
  window.__bumpSimGenShared = bumpSimGen;
  window.__stopSimLiveShared = function() { _simCadenceStop(); };
  // the coordinator's visibility probe reads this host's CURRENT
  // scope (the sim section's own lane — the per-surface state the
  // shared tick cannot reach from module level).
  window.__cartSimScopeNow = function() { return _simScopeStr; };

  function stopSimLive() {
    // [v2.2.1.5] the carteira's own timer left with the arbitration
    // (the shared coordinator owns the per-slot timer); this host's
    // stop now just disarms every slot's standing read (the old
    // _simLiveTimer behavior, one scope wider).
    _simCadenceStop();
  }

  // [v2.2.0.13] delta read — green when positive, red when negative,
  // NO "+" prefix (the user's ask: "no need for + when positive, but
  // when negative use red font").
  function simDeltaHtml(s) {
    if (s === null || s === undefined) return '';
    var neg = String(s).indexOf('-') >= 0;
    var zero = Math.abs(parseFloat(String(s).replace(/[^\d,.-]/g, '').replace('.', '').replace(',', '.')) || 0) < 0.005;
    var cls = zero ? 'val-zero' : (neg ? 'val-neg' : 'val-pos');
    return '<span class="cart-sim-delta ' + cls + '">' + esc(s) + '</span>';
  }

  function runSim(silent) {
    var trades = [];
    for (var i = 0; i < st.simRows.length; i++) {
      var r = st.simRows[i];
      var q = parseBr(r.qty), p = parseBr(r.price);
      if (!r.ticker || q === null) continue;
      // [v2.2.0.12] the price rides NULL when empty — the server
      // resolves it from the CURRENT quote at run time (live first,
      // last close as the fallback; the note names it in the results).
      trades.push({ ticker: r.ticker, type: r.type, quantity: q,
                    price: (p === null ? null : p) });
    }
    if (!trades.length) {
      if (!silent) $('cart-sim-msg').textContent =
        'Preencha ao menos uma operação (ativo e qtd — o preço pode ficar vazio).';
      return;
    }
    // [v2.2.1.2] THE ROWS SNAPSHOT (openai #3 — the response used to
    // save st.simRows AS THEY EXISTED AT RESPONSE TIME, so an edit
    // mid-flight could park new rows beside the old inputs' result;
    // the snapshot at request time is the set the answer answers).
    var rowsSnap = _cartSimNormRows(st.simRows).slice(0, 20);
    // [v2.2.1.4] THE COMMIT FENCE (openai #8A / deepseek Part B 8.1 —
    // the highest-priority integrity fix of the v2.2.1.3 review): the
    // snapshot's own FINGERPRINT rides the closure; an edit made
    // while this request was pending changes the live rows' fp, and
    // the late response then checks it BEFORE rendering or saving — a
    // mismatched answer is DISCARDED (the newer rows win, the old
    // result stays marked desatualizado — never a lost update, never
    // old inputs' numbers beside new rows).
    var rowsFp = _cartSimFp(rowsSnap);
    // [v2.2.0.13] the fence: this run's generation + scope ride the
    // closure; only a matching answer renders (the review's race — a
    // late response after 🧹/❌ or an account switch — dies here).
    var gen = bumpSimGen();
    var scope = scopeStr();
    _simScopeStr = scope;
    if (!silent) {
      $('cart-sim-results').innerHTML = '<span class="loading">⏳ Simulando…</span>';
    }
    api('POST', '/simulate', { scope: scope, trades: trades })
      .then(function(res) {
        if (gen !== _simGen || scope !== _simScopeStr) return;
        if (!res.ok) {
          // the silent cadence's honest read: a degraded answer stops
          // the follow (the user's pinned run names the error).
          stopSimLive();
          if (silent) return;
          $('cart-sim-results').innerHTML = '';
          $('cart-sim-msg').textContent = (res.j && res.j._error) || 'Erro.';
          return;
        }
        // [v2.2.1.4] the fence's own check — the live rows changed
        // under the request (an edit while pending): the answer is
        // for the OLD inputs, so it neither renders nor saves; the
        // newer rows stand and a re-run validates them.
        var curSlot = _cartSimGet(scope);
        if (_cartSimFp(_cartSimNormRows(st.simRows)) !== rowsFp ||
            _cartSimFp(curSlot.rows) !== rowsFp) {
          stopSimLive();
          if (!silent) {
            $('cart-sim-results').innerHTML = '';
            $('cart-sim-msg').textContent =
              'As operações mudaram durante a simulação — execute de novo.';
          }
          return;
        }
        $('cart-sim-msg').textContent = '';
        renderSimResults(res.j);
        // [v2.2.1.1] THE RESULT SAVES PER SCOPE (the user's ask: "not
        // only the operations, but the calculations per account are
        // saved kept") — the rows + the whole result payload persist
        // into the shared store's current scope slot; the Painel's
        // read-only widget and the next reload restore from it.
        // [v2.2.1.2] the SNAPSHOT saves — never the live rows a late
        // edit could have changed under the response.
        // [v2.2.1.4] the fence above guarantees the snapshot still
        // matches the live rows — the save can never roll them back.
        _cartSimSet(scope, rowsSnap, res.j);
        // [v2.2.1.0] the auto set rides the state (the F2 re-open
        // re-arm reads it — the standing read's own follow-the-market
        // set survives the panel close).
        st.simAuto = (res.j && res.j.auto_tickers) || [];
        armSimLive(res.j);
      })
      .catch(function() {
        if (gen !== _simGen || scope !== _simScopeStr) return;
        stopSimLive();
        if (!silent) {
          $('cart-sim-results').innerHTML = '';
          $('cart-sim-msg').textContent = 'Erro de rede ao simular — tente de novo.';
        }
      });
  }

  // [v2.2.0.13] the live cadence — only when the standing read still
  // has AUTO-PRICED trades (the server's auto_tickers set) AND the
  // sim section is the side panel's open one. Every tick re-runs
  // silently through the same fence.
  // [v2.2.1.0] openai P2 — THE TIMER CALLBACK CAPTURES THE FENCE: the
  // queued callback used to re-check only the panel state, so an
  // invalidated cadence (a 🧹/❌/level-switch that raced the already-
  // queued tick) could still START a new request; the captured
  // generation + scope make the late tick a silent no-op.
  // [v2.2.1.5] THE ARBITRATION (the review's P2): this host no longer
  // owns its own timer — the SHARED coordinator arms ONE timer per
  // store slot; the tick's ONE POST saves into the store and the
  // subscription below repaints THIS section when it is the open one
  // (the widget's twin repaint lives at module level). A fresh manual
  // run re-arms through the coordinator for its own scope.
  function armSimLive(j) {
    _simCadenceArm(_simScopeStr || 'all');
  }

  // [v2.2.1.5] the carteira's cadence SUBSCRIPTION (registered once
  // per carteira boot — the closure owns renderSimResults; a RE-boot
  // replaces the previous boot's subscription, never stacks): the
  // coordinator's fresh answer repaints the sim section only when
  // the side panel has it open on the same scope.
  _simCadenceSetCarteiraSub(function(scopeKey, j) {
    if (!(window._sidePanel && window._sidePanel.open &&
          window._sidePanel.sec === 'sim')) return;
    if (!_simScopeStr || String(scopeKey) !== String(_simScopeStr)) return;
    renderSimResults(j);
  });

  function renderSimResults(j) {
    var box = $('cart-sim-results');
    var html = '<div class="cart-sim-kpis">' +
      (j.kpis || []).map(function(k) {
        // [v2.2.0.13] THE DIFFERENCE LINE (the user's ask: "for
        // Patrimônio / Custo (PM) / Lucro não realizado / Lucro
        // realizado i want the difference") — each KPI keeps its
        // before → after read and GAINS the painted delta (green/red,
        // no "+" prefix) under it.
        return '<div class="cart-sim-kpi"' + (k.tooltip ? ' title="' + esc(k.tooltip) + '"' : '') + '>' +
          '<span class="cart-stat-l">' + esc(k.label) + '</span>' +
          '<span class="cart-sim-vals">' +
            '<span class="cart-sim-before">' + (k.before ? esc(k.before) : '—') + '</span>' +
            '<span class="cart-sim-arrow">→</span>' +
            '<span class="cart-sim-after">' + (k.after ? esc(k.after) : '—') + '</span>' +
          '</span>' +
          (k.delta_br ? '<span class="cart-sim-delta-row">' + simDeltaHtml(k.delta_br) + '</span>' : '') +
          '</div>';
      }).join('') + '</div>';
    // [v2.2.0.13] THE TOTALS STRIP (the user's asks: the Δ Lucro
    // realizado TOTAL + the buys/sells Σ) — one line over the trades
    // table: what the sells raise · what the buys cost · the realized
    // result's own total.
    var tot = j.totals || {};
    // [v2.2.1.2] THE COMPRAS − VENDAS READ (the user's ask: "instead
    // of Σ Δ Lucro realizado i want the difference between compras e
    // vendas") — the operations' own net flow replaces the realized
    // total on the strip (the per-row Lucro realizado keeps its
    // column; the panel edition and the Painel widget read the same).
    // [v2.2.2.5] THE DIRECTION FLIPS + THE BOTH-SIDES GATE (the user's
    // ask: "i want vendas - compras … if there isnt both operations,
    // hide resultado"): Resultado = Σ VENDAS − Σ COMPRAS, and a
    // one-sided simulation hides the read (no difference to read).
    var hasBuy = (j.trades || []).some(function(t) { return t.type !== 'sell'; });
    var hasSell = (j.trades || []).some(function(t) { return t.type === 'sell'; });
    if (tot.buys_br || tot.sells_br) {
      html += '<div class="cart-sim-totals">' +
        '<span title="O valor total das VENDAS simuladas (Σ qtd × preço)">❌ Vendas: <b>' +
          esc(tot.sells_br || '—') + '</b></span>' +
        '<span title="O valor total das COMPRAS simuladas (Σ qtd × preço)">✅ Compras: <b>' +
          esc(tot.buys_br || '—') + '</b></span>' +
        // [v2.2.1.3] "Compras − Vendas" → "Resultado" (the user's ask
        // — the short label reads as THE bottom line of the strip; the
        // tooltip keeps the math; the widget edition reads the same).
        // [v2.2.2.5] vendas − compras + the both-sides gate
        (hasBuy && hasSell
          ? '<span title="O resultado líquido das operações simuladas (Σ vendas − Σ compras — o fluxo de caixa líquido; positivo = mais vendas que compras)">Resultado: <b>' +
                simDeltaHtml(tot.flow_br || 'R$ 0,00') + '</b></span>'
          : '') +
        '</div>';
    }
    html += '<div class="cart-table-wrap"><table class="val-table cart-table"><thead><tr>' +
      // [v2.2.1.1] THE COMPACT Op. READ (the user's ask: "to save a
      // bit more space and make it fit on right side bar, just place
      // icon ✅ and tooltip Compra and header Op.") — the icon-only
      // cell with its tooltip, the header shrunk to "Op.".
      '<th>Ativo</th><th title="Operação — ❌ venda · ✅ compra">Op.</th><th class="th-num">Qtd</th>' +
      '<th class="th-num">Preço</th><th class="th-num">Valor (R$)</th>' +
      // [v2.2.1.2] THE Δ LEFT THE HEADER (the user's ask: "remove Δ
      // from Δ Lucro realizado" — the one-character saving that kills
      // the side panel's horizontal scrollbar) — the column keeps
      // its painted values (no "+" prefix, red/green by sign).
      '<th class="th-num">Lucro realizado</th>' +
      '<th class="th-num">Qtd após</th></tr></thead><tbody>' +
      (j.trades || []).map(function(t) {
        return '<tr><td class="cart-tk">' + esc(t.ticker) + '</td>' +
          '<td><span class="cart-op-ico" title="' +
            (t.type === 'sell' ? 'Venda' : 'Compra') + '">' +
            (t.type === 'sell' ? '❌' : '✅') + '</span></td>' +
          '<td class="val-val">' + esc(t.qty_br) + '</td>' +
          // [v2.2.1.1] THE PRICE COLOR SCHEME on Preço (the user's
          // ask) — the same {pill, text, range} palette the Ações
          // Última rides (contract.price_pill precomputed server-
          // side; homePricePill is the one renderer).
          '<td class="val-val">' + (t.price_color
            ? homePricePill(t.price_color, t.price_br)
            : esc(t.price_br)) + '</td>' +
          '<td class="val-val">' + esc(t.value_br || '—') + '</td>' +
          // [v2.2.0.13] Δ Lucro realizado WITHOUT the "+" prefix —
          // negative wears the red font, positive the green (the
          // simDeltaHtml read; the user's own rule).
          '<td class="val-val">' + simDeltaHtml(t.delta_realized_br) + '</td>' +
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
      box.innerHTML = '<div class="cart-alerts-banner">⚠️ ' +
        triggered.map(function(a) {
          return '<span class="cart-alert-chip" title="Alerta: ' +
            esc(a.ticker) + (a.op === 'above' ? ' acima de ' : ' abaixo de ') +
            esc(a.price_br) + ' — cotação ' + esc(a.current || '—') +
            (a.quote_date ? ' (pregão ' + esc(fmtDate(a.quote_date)) + ')' : '') +
            '. Gerencie em ⚠️ Alertas de preço (topo direito).">' +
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

  // [v2.2.0.13] openai P3 (the v2.2.0.12 review) — THE OPTIONAL HINTS
  // CALLBACK: brCents/brQtyMask used to call updateHints() on every
  // input/paste — the TRANSACTION form's own hint updater. Every other
  // masked field (the 🔔 Alerts price, any future mask host) triggered
  // an unrelated transaction-hint refresh on each keystroke. Callers
  // now pass { hints: true } ONLY when they own the transaction hints;
  // every other mask host types silently.
  function brCents(el, opts) {
    var hints = opts && opts.hints;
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
      if (hints) updateHints();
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
      if (hints) updateHints();
    });
  }

  function brQtyMask(el, opts) {
    var hints = opts && opts.hints;
    // Quantity: digits + ONE comma (fractional lots), max 4 decimals.
    el.addEventListener('input', function() {
      var v = el.value;
      var parts = v.split(',');
      var int = parts[0].replace(/\D/g, '');
      var dec = parts.length > 1 ? ',' + parts[1].replace(/\D/g, '').slice(0, 4) : '';
      el.value = int + dec;
      if (hints) updateHints();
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

  // The buy/sell/corporate form — [v2.2.0.9] a PANEL SECTION now (the
  // user's ask: "add ➕ Transação to right side bar as was done to ➕
  // Movimentação, ofc, its per page"). The fields/masks/errors live on;
  // the section's wrapper keeps the cart-tx-modal id so every $()
  // lookup answers.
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
    // [v2.2.0.9] the PANEL door — the section opens like ⚙️ (the form
    // itself lives in base.html's sp-sec-tx; the wrapper keeps the
    // cart-tx-modal id so every $() lookup above keeps answering).
    if (typeof window.__spOpen === 'function') window.__spOpen('tx');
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
      // [v1.22.3] ↩️ undo toast — the mutation response carries the
      // token; 12s to regret.
      // [v2.2.0.9] the panel section closes (the old dialog's close)
      if (typeof window.__spClose === 'function') window.__spClose();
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
      // [v2.2.0.9] the panel section closes (the old dialog's close)
      if (typeof window.__spClose === 'function') window.__spClose();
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

  // ── [v2.2.0.10] ⭐ Observados & Cadastro — the old ⚙️ Gerenciar
  //   modal, retired into the side panel's assets section (the user's
  //   ask: "add to the right sidebar"). The body renders into
  //   #cart-manage-body (the panel section's own scroller); the panel's
  //   ensureSection and the header button both reach it through
  //   __cartManageRender (the bootManageSection pattern). ──
  // [v2.2.1.3] THE SUBTABS (the user's ask: the section's management
  // items organized as sub-tabs — ⭐ Observados · 📇 Cadastro · 🧱
  // Colunas · 💾 Backup — instead of one long scroll; the new 🧱
  // Colunas da tabela manages the SAME home.watch_columns the Painel's
  // ⚙️ owns: one list, every surface). The column-drag state lives at
  // the closure level (it survives the per-mutation re-renders).
  var _cwDragLi = null;
  function renderManage() {
    var box = $('cart-manage-body');
    var html = '';
    var tab = st.assetsTab || 'watch';
    var TABS = [
      { key: 'watch', label: '⭐ Observados',
        title: 'Adicionar/remover os tickers observados no Painel' },
      { key: 'cadastro', label: '📇 Cadastro',
        title: 'Nome e setor dos tickers da carteira (fonte CVM)' },
      { key: 'cols', label: '🧱 Colunas',
        title: 'Quais colunas a tabela 🔎 Tickers Observados mostra e em que ordem (Painel e Carteira — a mesma lista)' },
      { key: 'backup', label: '💾 Backup',
        title: 'Exportar/restaurar o arquivo da carteira' },
    ];
    html += '<div class="subtab-nav" role="tablist">' + TABS.map(function(t) {
      return '<button type="button" role="tab" class="subtab-btn' +
        (t.key === tab ? ' active' : '') +
        '" data-assets-tab="' + esc(t.key) + '" aria-selected="' +
        (t.key === tab) + '" title="' + esc(t.title) + '">' +
        esc(t.label) + '</button>';
    }).join('') + '</div>';

    // [v2.2.0.11] openai/deepseek — THE RAIL-BEFORE-DATA HONESTY: the
    // section can open BEFORE the directory GET lands (the panel's
    // ensureSection fires at drawer-open; st.watchlist/tickers are the
    // BOOT's own state). A null st.dir rendered "Nenhum ticker
    // observado" — a false empty indistinguishable from "nothing
    // watched". The loading state says what is actually happening
    // ([v2.2.1.3] only on the two tabs that actually read st.dir).
    if (st.dir === null && (tab === 'watch' || tab === 'cadastro')) {
      html += '<p class="cart-muted">⏳ Carregando observados e cadastro…</p>';
    }

    // ⭐ Tickers observados
    if (tab === 'watch') {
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
      html += '<p class="cart-muted">💡 A tabela 🔎 Tickers Observados aparece no ' +
        'Painel e aqui na Carteira (página de usuários e de cada usuário); a ' +
        'página da conta mantém o foco no livro dela.</p>';
      html += '</section>';
    }

    // 📇 Cadastro (ticker metadata)
    if (tab === 'cadastro') {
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
    }

    // [v2.2.1.3] 🧱 Colunas da tabela — the ⭐ table's column manager
    // (the user's ask: the ⚙️ gains the missing management item). It
    // edits the SAME home.watch_columns list the Painel's own ⚙️
    // Gerenciar ⭐ owns — one source of truth, every surface (Painel,
    // the Carteira's users/user pages) re-renders from it; the
    // account-level page does not render the table, but the manager
    // stays reachable from any carteira page (the columns are a
    // global preference, not a page's own).
    if (tab === 'cols') {
      html += '<section class="cart-manage-sec"><h4>🧱 Colunas da tabela</h4>' +
        '<p class="cart-muted">💡 Quais colunas a tabela 🔎 Tickers Observados ' +
        'mostra e em que ordem — a mesma lista do Painel (uma só fonte: ' +
        'mude aqui, mude lá). Desmarque ou 🗑️ para ocultar, ordene com ' +
        '▲▼ ou arrastando pelo ⠿.</p>';
      if (st.watchColsCfg === null) {
        html += '<p class="cart-muted">⏳ Carregando as colunas…</p>';
      } else {
        var colsAll = Object.keys(WATCH_COLUMNS);
        var colsCur = st.watchColsCfg.slice();
        var hiddenCols = colsAll.filter(function(c) {
          return colsCur.indexOf(c) < 0;
        });
        html += colsCur.length
          ? '<ul class="cart-manage-list" data-cw-list>' +
              colsCur.map(function(c, i) {
                return '<li data-cw-key="' + esc(c) + '">' +
                  '<span class="hm-drag-handle" draggable="true" ' +
                  'title="⠿ Arraste para reordenar" aria-label="Arraste para reordenar">⠿</span>' +
                  '<label class="hm-card-label">' +
                  '<input type="checkbox" checked data-cw-col="' + esc(c) + '">' +
                  '<span class="cart-mname">' + esc(WATCH_COLUMNS[c].title) + '</span></label>' +
                  '<span class="cart-actions">' +
                  '<button class="cart-icon-btn" data-cw-up="' + i + '"' +
                    (i === 0 ? ' disabled' : '') + ' title="▲ Mover para cima">▲</button>' +
                  '<button class="cart-icon-btn" data-cw-down="' + i + '"' +
                    (i === colsCur.length - 1 ? ' disabled' : '') + ' title="▼ Mover para baixo">▼</button>' +
                  '<button class="cart-icon-btn" data-cw-del="' + i +
                    '" title="🗑️ Ocultar coluna">🗑️</button></span></li>';
              }).join('') + '</ul>'
          : '<p class="cart-muted">Nenhuma coluna marcada — a tabela ⭐ usa o catálogo padrão.</p>';
        if (hiddenCols.length) {
          html += '<div class="hm-hidden-row"><span class="hm-hidden-title">Ocultas:</span>' +
            hiddenCols.map(function(c) {
              return '<button class="cart-btn hm-enable" data-cw-show="' + esc(c) +
                '" title="Mostrar na tabela">+ ' + esc(WATCH_COLUMNS[c].title) + '</button>';
            }).join('') + '</div>';
        }
      }
      html += '</section>';
    }

    // [v2.2.0.12] 🔔 ALERTAS DE PREÇO LEFT THIS BODY (the user's ask:
    // "🔔 Alertas de preço remove from inside the config and add to
    // carteira top right buttons, but clicking it will open on right
    // side bar") — the section now renders its OWN panel tab
    // (sp-sec-alerts, reached by the header's 🔔 button); the form,
    // the live list and its wiring live in renderAlertsSection.

    // [v1.22.3] 💾 Backup — export the store JSON / restore from a file
    // (validate-then-swap on the server; the .bak of the current file
    // is automatic).
    if (tab === 'backup') {
      html += '<section class="cart-manage-sec"><h4>💾 Backup da carteira</h4>' +
        '<p class="cart-muted">💡 O arquivo é o webui_portfolio.json completo — ' +
        'usuários, contas, transações, alertas e notas importadas.</p>' +
        '<div class="cart-backup-row">' +
        '<button class="cart-btn" id="cart-export-btn">⬇️ Exportar (JSON)</button>' +
        '<button class="cart-btn" id="cart-restore-btn">⬆️ Restaurar arquivo…</button>' +
        '<input type="file" id="cart-restore-file" accept="application/json,.json" hidden>' +
        '</div></section>';
    }

    box.innerHTML = html;

    // [v2.2.1.3] the subtab switches — st.assetsTab survives the
    // re-renders (and the panel close/re-open).
    box.querySelectorAll('[data-assets-tab]').forEach(function(b) {
      b.addEventListener('click', function() {
        var v = b.getAttribute('data-assets-tab');
        st.assetsTab = (v === 'cadastro' || v === 'cols' || v === 'backup')
          ? v : 'watch';
        renderManage();
      });
    });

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

    // [v2.2.1.3] 🧱 the column manager's own wiring (the same
    // immediate-save flow the Painel's ⚙️ Gerenciar ⭐ owns: a
    // mutation re-renders, PUTs home.watch_columns, and reloads every
    // ⭐ surface).
    function saveWatchCols(cols) {
      st.watchColsCfg = cols.slice();
      if (WATCH_WIDGET.ovData) WATCH_WIDGET.ovData.watch_columns = cols.slice();
      renderManage();
      fetch('/api/webui/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 'home.watch_columns': cols })
      }).then(function(r) { return r.json(); }).then(function(j) {
        var m = $('cart-manage-msg');
        if (m) m.textContent = j && j.ok
          ? '✅ Colunas salvas' : '⚠️ Não foi possível salvar as colunas';
        loadCartWatch();   // the carteira's own ⭐ read repaints
      }).catch(function() {
        var m = $('cart-manage-msg');
        if (m) m.textContent = '⚠️ Erro de rede ao salvar as colunas';
      });
    }
    box.querySelectorAll('[data-cw-col]').forEach(function(cb) {
      cb.addEventListener('change', function() {
        var c = cb.getAttribute('data-cw-col');
        var cols = (st.watchColsCfg || []).slice();
        if (!cb.checked) cols = cols.filter(function(x) { return x !== c; });
        saveWatchCols(cols);
      });
    });
    box.querySelectorAll('[data-cw-up]').forEach(function(b) {
      b.addEventListener('click', function() {
        var i = parseInt(b.getAttribute('data-cw-up'), 10);
        var cols = (st.watchColsCfg || []).slice();
        if (i > 0) {
          var t = cols[i - 1]; cols[i - 1] = cols[i]; cols[i] = t;
          saveWatchCols(cols);
        }
      });
    });
    box.querySelectorAll('[data-cw-down]').forEach(function(b) {
      b.addEventListener('click', function() {
        var i = parseInt(b.getAttribute('data-cw-down'), 10);
        var cols = (st.watchColsCfg || []).slice();
        if (i >= 0 && i < cols.length - 1) {
          var t = cols[i + 1]; cols[i + 1] = cols[i]; cols[i] = t;
          saveWatchCols(cols);
        }
      });
    });
    box.querySelectorAll('[data-cw-del]').forEach(function(b) {
      b.addEventListener('click', function() {
        var i = parseInt(b.getAttribute('data-cw-del'), 10);
        var cols = (st.watchColsCfg || []).slice();
        cols.splice(i, 1);
        saveWatchCols(cols);
      });
    });
    box.querySelectorAll('[data-cw-show]').forEach(function(b) {
      b.addEventListener('click', function() {
        var c = b.getAttribute('data-cw-show');
        var cols = (st.watchColsCfg || []).slice();
        if (cols.indexOf(c) < 0) cols.push(c);
        saveWatchCols(cols);
      });
    });
    // the ⠿ drag — dragstart arms, dragover reorders live, the drop
    // commits the DOM order back into the list (the Painel's own
    // pattern, one immediate save).
    var cwList = box.querySelector('[data-cw-list]');
    if (cwList) {
      cwList.querySelectorAll('li[data-cw-key]').forEach(function(li) {
        li.addEventListener('dragstart', function() { _cwDragLi = li; });
        li.addEventListener('dragend', function() { _cwDragLi = null; });
        li.addEventListener('dragover', function(e) {
          if (!_cwDragLi || _cwDragLi === li) return;
          e.preventDefault();
          var r = li.getBoundingClientRect();
          var after = (e.clientY - r.top) > r.height / 2;
          if (after && li.nextElementSibling !== _cwDragLi) {
            li.parentNode.insertBefore(_cwDragLi, li.nextElementSibling);
          } else if (!after && li.previousElementSibling !== _cwDragLi) {
            li.parentNode.insertBefore(_cwDragLi, li);
          }
        });
        li.addEventListener('drop', function(e) {
          if (!_cwDragLi) return;
          e.preventDefault();
          var order = [];
          cwList.querySelectorAll('li[data-cw-key]').forEach(function(n) {
            order.push(n.getAttribute('data-cw-key'));
          });
          _cwDragLi = null;
          saveWatchCols(order);
        });
      });
    }
    // the lazy columns fetch — the first 🧱 open resolves
    // home.watch_columns (fail-open: a failed fetch falls back to the
    // client catalog, the manager stays usable).
    if (tab === 'cols' && st.watchColsCfg === null) {
      fetch('/api/webui/settings?_t=' + Date.now())
        .then(function(r) { return r.json(); })
        .then(function(j) {
          var vals = {};
          (j && j.sections || []).forEach(function(s) {
            (s.settings || []).forEach(function(x) { vals[x.key] = x.value; });
          });
          if (j && j.values && typeof j.values === 'object') {
            Object.keys(j.values).forEach(function(k) { vals[k] = j.values[k]; });
          }
          var cols = (Array.isArray(vals['home.watch_columns'])
            ? vals['home.watch_columns'] : []).map(String)
            .filter(function(c) { return WATCH_COLUMNS[c]; });
          if (!cols.length) cols = Object.keys(WATCH_COLUMNS);
          st.watchColsCfg = cols;
          renderManage();
        })
        .catch(function() {
          st.watchColsCfg = Object.keys(WATCH_COLUMNS);
          renderManage();
        });
    }

    // [v1.22.3] backup wiring (the section above).
    // [v2.2.0.12] wireAlertsManage MOVED OUT — the alerts body lives in
    // its own panel section now (renderAlertsSection owns its wiring).
    if (tab === 'backup') wireBackupManage();
  }
  // [v2.2.0.10] THE PANEL BRIDGE — the side panel's ensureSection
  // renders the ⭐ assets section through this door (renderManage is
  // closure-private to the carteira boot; the panel's own boot can
  // never reach it directly — the same reason initHomeManage is a
  // global for the 'manage' section).
  window.__cartManageRender = renderManage;
  // [v2.2.1.3] THE SUBTAB DEEP LINK — the ⭐ table's own Gerenciar
  // button (data-cw-manage) opens the assets section straight on the
  // 🧱 Colunas subtab; any surface can request another subtab too.
  window.__cartAssetsOpenSub = function(sub) {
    st.assetsTab = (sub === 'cadastro' || sub === 'cols' || sub === 'backup')
      ? sub : 'watch';
    renderManage();
  };
  // [v2.2.1.4] THE CROSS-SURFACE COLS CACHE INVALIDATION (deepseek #4
  // — the v2.2.1.3 review): the Carteira caches the resolved
  // home.watch_columns in st.watchColsCfg; a save made through the
  // PAINEL's own ⚙️ (the shared ⭐ table's drag order) never
  // invalidated it, so reopening the Carteira's 🧱 served the stale
  // order until a full reload. Every Painel-side column save calls
  // this hook — the next 🧱 open refetches.
  window.__cartWatchColsInvalidate = function() {
    st.watchColsCfg = null;
  };

  // ── [v2.2.0.12 → v2.2.1.11] 🔔 ALERTAS DE PREÇO — GLOBAL PANEL SECTION ──
  // The alerts form + live list now live at TOP LEVEL (the user's
  // ask: "add to the right side bar config, so we can set or edit
  // from main config as well" — the ⚠️ Alertas de preço tab answers
  // on EVERY page's ⚙️ sidebar, not only the Carteira's). The section
  // itself renders through the GLOBAL module defined just before
  // initCarteiraPage (window.__cartAlertsRender reaches it from any
  // page); what stays HERE is the carteira-only refresh hook — an
  // alert add/delete repaints the account banner (loadState) when
  // the Carteira is the page under the panel.
  // [v2.2.1.12] openai 4 — THE CONNECTED GUARD: the bridge only
  // fires while the Carteira that armed it is still IN the document
  // (an alert add/delete on ANOTHER page used to call the stale
  // closure — a pointless /state fetch touching detached-page state;
  // the afterSettle handler below also clears the bridge when the
  // settled page is not the Carteira).
  window.__cartRefreshState = function() {
    if (!root || !root.isConnected) return;
    loadState();
  };
  window.__cartSimRender = renderSimSection;
  // [v2.2.0.13] THE INVALIDATION TWIN (openai P2's other half) — the
  // panel's own lifecycle calls this when the user LEAVES the sim
  // section: the live cadence stops and the generation fence rises,
  // so a late answer can never repaint into another section's body.
  window.__cartSimInvalidate = function() {
    stopSimLive();
    bumpSimGen();
    _simScopeStr = '';
  };

  // ── [v1.22.3 → v2.2.1.11] the alerts list/wiring moved to the
  // GLOBAL module before initCarteiraPage (loadAlertsManage /
  // wireAlertsManage were closure-private to the Carteira boot, so
  // the panel section went blank on every other page — the user's
  // ask put the config on every page's sidebar).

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
              // [v2.2.0.10] the panel closes itself (the old modal's
              // .close() — the restore lands back on the fresh state).
              if (typeof window.__spClose === 'function') window.__spClose();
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
      // [v2.2.0.12] 🧪 Simular opens the RIGHT SIDE BAR now (the
      // user's ask: "make simular open on right side bar") — the
      // modal retired into the panel's own sim section; the rows
      // PERSIST (st.simRows) until 🧹 Limpar or the per-row ❌.
      else if (act === 'sim') {
        if (typeof window.__spOpen === 'function')
          window.__spOpen('sim');
      }
      else if (act === 'manage') {
        // [v2.2.0.10] the panel door — the modal retired into the ⭐
        // assets section (the user's ask: "add to the right sidebar");
        // the button opens the drawer ON it, the section's own boot
        // renders the body.
        if (typeof window.__spOpen === 'function') {
          $('cart-manage-msg').textContent = '';
          window.__spOpen('assets');
        }
      }
      // [v2.2.0.12] 🔔 ALERTAS' own door (the user's ask: "remove from
      // inside the config and add to carteira top right buttons, but
      // clicking it will open on right side bar") — the section
      // renders its own rail tab now.
      else if (act === 'alerts') {
        if (typeof window.__spOpen === 'function') {
          var am = $('cart-alerts-msg');
          if (am) am.textContent = '';
          window.__spOpen('alerts');
        }
      }
      // [v2.2.0.12] 🧩 GERENCIAR GRID's door (the user's ask: "🧩
      // Gerenciar Grid to all") — the panel's grids manager, scoped
      // to the current level's grids.
      else if (act === 'grids') {
        if (typeof window.__spOpen === 'function')
          window.__spOpen('grids');
      }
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
        // [v2.2.0.8] the proventos view's URL carries its SUBTAB (the
        // last-chosen sub survives the reload — the deep-link the
        // prov pills push, kept honest when the view pill itself is
        // the door)
        var _vu = viewUrl(st.view);
        if (st.view === 'proventos') {
          _vu = levelUrl(st.level) + '/' +
            (PROV_SUB_SLUGS[st.provTab || 'visao'] || 'proventos');
        }
        try { history.pushState({ webuiNav: 'self' }, '',
                                _vu + location.search); }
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
  // [v2.2.0.9] the ➕ Transação form is a PANEL SECTION now too (not a
  // dialog — the generic dialog wiring above no longer covers it): the
  // 💾 saves, the cancel closes the drawer, and Enter NEVER submits the
  // form (a reload would wipe the page state) — the Movimentação
  // wiring, copied verbatim.
  var _txPanel = $('cart-tx-modal');
  if (_txPanel) {
    // the RAIL's own ➕ button fills the form too (a direct rail click
    // never left the account select empty — openTxModal is the ONE
    // populate path)
    var _txBtn = document.getElementById('sp-tab-tx');
    if (_txBtn) _txBtn.addEventListener('click', function() {
      openTxModal();
    });
    _txPanel.querySelector('[data-save]').addEventListener('click', saveTx);
    _txPanel.querySelectorAll('[data-close]').forEach(function(b) {
      b.addEventListener('click', function() {
        if (typeof window.__spClose === 'function') window.__spClose();
      });
    });
    var _txForm = _txPanel.querySelector('form');
    if (_txForm) _txForm.addEventListener('submit', function(e) {
      e.preventDefault();
    });
  }
  // [v2.2.0.8] the aporte/retirada form is a PANEL SECTION now (not
  // a dialog — the generic dialog wiring above no longer covers it):
  // the 💾 saves, the cancel closes the drawer, and Enter NEVER
  // submits the form (a reload would wipe the page state).
  var _fundPanel = $('cart-fund-modal');
  if (_fundPanel) {
    // the RAIL's own ➕ button fills the form too (a direct rail click
    // never left the account select empty — openFundModal is the ONE
    // populate path)
    var _movBtn = document.getElementById('sp-tab-mov');
    if (_movBtn) _movBtn.addEventListener('click', function() {
      openFundModal();
    });
    _fundPanel.querySelector('[data-save]').addEventListener('click', saveFund);
    _fundPanel.querySelectorAll('[data-close]').forEach(function(b) {
      b.addEventListener('click', function() {
        if (typeof window.__spClose === 'function') window.__spClose();
      });
    });
    var _fundForm = _fundPanel.querySelector('form');
    if (_fundForm) _fundForm.addEventListener('submit', function(e) {
      e.preventDefault();
    });
  }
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
  // [v2.2.0.13] { hints: true } — THESE fields own the transaction
  // hints (the mask's optional callback; every other host — the 🔔
  // Alerts price — types silently now).
  brDateMask($('cart-tx-date'));
  brQtyMask($('cart-tx-qty'), { hints: true });
  brCents($('cart-tx-price'), { hints: true });
  brCents($('cart-tx-fees'), { hints: true });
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
  // [v2.2.0.8] document-level — the Movimentação form's date buttons
  // live OUTSIDE #carteira-root (the side panel), so the root-scoped
  // query missed them (the calendar button did nothing).
  document.querySelectorAll('.cart-date-btn').forEach(function(btn) {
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
  // [v2.2.0.9] the tx form is a PANEL SECTION now — the old dialog's
  // .open becomes "the side panel is open ON the tx section" (the
  // stale-response guards below keep their meaning).
  function txPanelOpen() {
    return !!(window._sidePanel && window._sidePanel.open &&
              window._sidePanel.sec === 'tx');
  }
  function maybeFetchPrice() {
    var m = $('cart-tx-modal');
    var seq = ++_priceFetchSeq;         // invalidate the in-flight one
    if (!m || !txPanelOpen()) return;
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
          if (!txPanelOpen()) return;    // panel closed mid-flight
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
  // [v2.2.0.9] the price re-fetch link's delegated handler moved to the
  // tx form's own wrapper — the link renders inside cart-tx-price-hint,
  // which now lives in the SIDE PANEL (outside #carteira-root, the
  // v2.2.0.8 date-button lesson), and the wrapper persists across htmx
  // swaps (the _booted-style guard keeps a re-entry from stacking
  // duplicate listeners — the _provRcDlg pattern).
  var _txRefetchHost = $('cart-tx-modal');
  if (_txRefetchHost && !_txRefetchHost._refetchBooted) {
    _txRefetchHost._refetchBooted = true;
    _txRefetchHost.addEventListener('click', function(e) {
    var a = e.target && e.target.closest
      ? e.target.closest('[data-price-refetch]') : null;
    if (!a) return;
    e.preventDefault();
    // a manual re-fetch fills even a typed price
    var m = $('cart-tx-modal');
    if (!m || !txPanelOpen()) return;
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
        // [v2.2.0.10] THE MANUAL TWIN'S OWNERSHIP CHECKS (the openai
        // review's transaction-panel finding): the automatic fetch
        // re-verifies the panel is still open ON tx and the form still
        // carries the SAME (ticker, date) — the manual re-fetch only
        // checked the sequence, so a user who clicked the link and
        // then changed ticker/date/section got the OLD price written
        // into the NEW form. The response belongs to the state it
        // captured, nothing else.
        if (!txPanelOpen()) return;
        var tkNow = ($('cart-tx-ticker').value || '').trim().toUpperCase();
        var isoNow = brToIso($('cart-tx-date').value);
        if (tkNow !== tk || isoNow !== iso) return;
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
  }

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
