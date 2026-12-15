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
                       evolucao: 'perf', alocacao: 'alloc',
                       // [v2.2.2.2] the 🕵️ Insiders tab (the user's
                       // ask: the insiders actions related to the
                       // companies each carteira holds — clusters).
                       insiders: 'insiders',
                       // [v2.1.15] the 📅 Diário deep link — a SUBTAB of
                       // Evolução (readView arms st.perfTab).
                       // [v2.1.15.4] the 🔴 LIVE family (the user's rename:
                       // "rename 📅 Diário to LIVE and make subtabs Anual -
                       // Mensal - Diario") — readView arms st.perfTab +
                       // st.liveTab; the legacy 'evolucao-diario' keeps
                       // working (→ LIVE + the Diário sub-tab).
                       // [v2.1.15.7] the Curva/Atribuição subtabs reach
                       // the URL too (the user's ask: "make subtabs 📈
                       // Curva, 🧮 Atribuição — URLs as well"): evolucao-
                       // atribuicao arms st.perfTab='attr'; the bare
                       // evolucao (and the evolucao-curva alias) is the
                       // Curva default.
                       'evolucao-curva': 'perf',
                       'evolucao-atribuicao': 'perf',
                       'evolucao-diario': 'perf',
                       'evolucao-live': 'perf',
                       'evolucao-live-anual': 'perf',
                       'evolucao-live-mensal': 'perf',
                       // [v2.2.0] the 💸 Taxas subtab (the fee-drag
                       // analyzer's UI — backend shipped at .9).
                       'evolucao-taxas': 'perf',
                       // [v2.2.0.8] the Proventos subtabs (the user's
                       // ask: assign URLs to the tabs) — all four open
                       // the proventos view; readView arms data-provsub.
                       'proventos': 'proventos',
                       'proventos-visao': 'proventos',
                       'proventos-eventos': 'proventos',
                       'proventos-previsao': 'proventos',
                       'proventos-sustentabilidade': 'proventos' };
var CART_VIEW_SLUGS = { positions: 'posicoes', txs: 'transacoes', caixa: 'caixa',
                        proventos: 'proventos', agenda: 'agenda', events: 'eventos',
                        perf: 'evolucao', alloc: 'alocacao',
                        // [v2.2.2.2] the 🕵️ Insiders view's own URL
                        // segment (/carteira/conta/{id}/insiders).
                        insiders: 'insiders' };
// [v2.1.15] the 📅 Diário is a SUBTAB of Evolução (not its own view) —
// the URL deep link /evolucao/diario opens the perf view WITH the
// diario subtab pre-armed (st.perfTab).
var CART_SUBVIEW_SLUGS = { diario: 'diario' };

// ═══ [v2.2.1.11] ⚠️ ALERTAS DE PREÇO — the GLOBAL sidebar section ════════
// The user's ask: "painel > ⚙️ Configurações > ⚠️ Alertas de preço —
// add to the right side bar config, so we can set or edit from main
// config as well". The section was Carteira-only (data-sp-page) and
// its renderer lived INSIDE initCarteiraPage's closure — the body
// rendered nowhere else. The trio (form + live list + wiring) now
// lives at TOP LEVEL with its own small helpers, so EVERY page's ⚙️
// sidebar renders and edits the same alerts store (the account
// banner still repaints through window.__cartRefreshState when the
// Carteira IS the page under the panel).
function _alertsById(id) { return document.getElementById(id); }
function _alertsApi(method, path, body) {
  // the portfolio API wrapper's top-level twin (the alerts store
  // lives under /api/webui/portfolio) — same non-JSON degrade.
  return fetch('/api/webui/portfolio' + path, {
    method: method,
    headers: body !== undefined
      ? { 'Content-Type': 'application/json' } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined
  }).then(function(r) {
    return r.text().then(function(txt) {
      var j = null;
      try { j = JSON.parse(txt); } catch (e) { /* not JSON */ }
      return { ok: r.ok, j: j };
    });
  });
}
function _alertsParseBr(v) {
  // parseBr's top-level twin — "12,34" → 12.34; "3.65" (US decimal)
  // → 3.65; "1.234" (PT-BR thousands) → 1234.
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
function _alertsCents(el) {
  // brCents' top-level twin (no hints) — the POS-style money mask:
  // digits fill from the cents (1·2·3·4 → 0,01 → 0,12 → 1,23 → 12,34);
  // a typed ','/ '.' switches to explicit decimals; deleting the
  // comma returns to the cents-fill mode.
  // [v2.2.1.12] openai 1 — THE PASTE TWIN (the Carteira's brCents
  // owns one; the alerts' copy dropped it): pasting "0,0432" used to
  // ride the cents-fill input path ("00432" → 4,32 — a 100× error);
  // the paste now parses through _alertsParseBr and lands the whole
  // value with the explicit-decimals mode armed.
  function fmt(n) {
    var s = String(Math.round(n)).padStart(3, '0');
    return s.slice(0, -2) + ',' + s.slice(-2);
  }
  function setMoney(v) {
    // the Carteira's own moneyStr/setMoney pair, verbatim: a value
    // under R$ 1 keeps its 4 decimals (penny stocks, 0,0432), every
    // other value lands with 2 — and the explicit-decimals mode arms
    // itself exactly when the landed value carries > 2 decimals.
    if (v === null || v === undefined || isNaN(v) || v < 0) {
      el.value = '';
      el._explicit = false;
      return;
    }
    var dec = (v > 0 && v < 1) ? 4 : 2;
    var n = Math.round(v * Math.pow(10, dec)) / Math.pow(10, dec);
    el.value = String(n).replace('.', ',');
    el._explicit = ((el.value.split(',')[1] || '').length > 2);
  }
  el.addEventListener('keydown', function(e) {
    if (e.key === ',' || e.key === '.') {
      e.preventDefault();
      if (!el._explicit) {
        el._explicit = true;
        if (!el.value.replace(/\D/g, '')) el.value = '0,';
      }
    }
  });
  el.addEventListener('paste', function(e) {
    var txt = e.clipboardData ? e.clipboardData.getData('text') : '';
    e.preventDefault();
    setMoney(_alertsParseBr(txt));   // "3,65"/"3.65"/"0,0432" land right
  });
  el.addEventListener('input', function() {
    var v = el.value;
    if (el._explicit) {
      if (v.indexOf(',') < 0) {
        el._explicit = false;
        var back = v.replace(/\D/g, '').slice(0, 11);
        el.value = back === '' ? '' : fmt(parseInt(back, 10));
      } else {
        var parts = v.split(',');
        el.value = parts[0].replace(/\D/g, '') + ',' +
                   (parts[1] || '').replace(/\D/g, '').slice(0, 4);
      }
    } else {
      var dd = v.replace(/\D/g, '').slice(0, 11);
      el.value = dd === '' ? '' : fmt(parseInt(dd, 10));
    }
  });
}
function loadAlertsManage() {
  var box = _alertsById('cart-alert-list');
  if (!box) return;
  _alertsApi('GET', '/alerts').then(function(res) {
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
          ? '<span class="val-pos">⚠️ disparado</span>'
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
        _alertsApi('DELETE', '/alerts/' + b.getAttribute('data-dal'))
          .then(function() {
            if (typeof window.__cartRefreshState === 'function')
              window.__cartRefreshState();
            loadAlertsManage();
          });
      });
    });
  });
}
function wireAlertsManage() {
  var addBtn = _alertsById('cart-alert-add');
  if (!addBtn) return;
  var priceEl = _alertsById('cart-alert-price');
  _alertsCents(priceEl);
  function doAddAlert() {
    var tk = (_alertsById('cart-alert-ticker').value || '').trim().toUpperCase();
    var price = _alertsParseBr(priceEl.value);
    _alertsApi('POST', '/alerts', {
      ticker: tk, op: _alertsById('cart-alert-op').value, price: price,
    }).then(function(res) {
      // [v2.2.0.13] openai P1 — THE MESSAGE TARGET IS THE ALERTS'
      // OWN (cart-alerts-msg): both the error and the clear ride the
      // section the user is looking at now.
      var msgEl = _alertsById('cart-alerts-msg');
      if (!res.ok) {
        if (msgEl) msgEl.textContent =
          (res.j && res.j.errors && (res.j.errors.ticker ||
                                     res.j.errors.price)) || 'Alerta inválido.';
        return;
      }
      if (msgEl) msgEl.textContent = '';
      _alertsById('cart-alert-ticker').value = '';
      priceEl.value = '';
      if (typeof window.__cartRefreshState === 'function')
        window.__cartRefreshState();
      loadAlertsManage();
    });
  }
  addBtn.addEventListener('click', doAddAlert);
  _alertsById('cart-alert-ticker').addEventListener('keydown', function(e) {
    if (e.key === 'Enter') { e.preventDefault(); doAddAlert(); }
  });
}
function renderAlertsSection() {
  var box = _alertsById('cart-alerts-body');
  if (!box) return;
  box.innerHTML =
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
    '<div id="cart-alert-list"></div>';
  loadAlertsManage();
  wireAlertsManage();
}
// [v2.2.0.12] the panel bridge — TOP-LEVEL now (every page's
// ensureSection('alerts') reaches it; the Carteira's own banner
// repaint rides window.__cartRefreshState).
window.__cartAlertsRender = renderAlertsSection;

