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
  if (data.kpis && data.kpis.length) html += PageGrids.kpis(panel.id, data.kpis);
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

// ═══ [v2.2.1.0] Extra tab — the NON-COMMON instruments ═══════════════
// The user's ask: "i want to add an Extra tab page, for non common
// situations have subtabs, where we have from SctyCtgyNm STOCK FUTURE,
// RECEIPTS, RIGHTS, WARRANT and Block Trading … also from SgmtNm
// Equity Block Trading Lot". Five lazy panes over the generic
// /sections/extra:<sub> endpoint (FLAT payloads — KPIs + sections; the
// loadGovSubtab pattern, no custom renderer).
window.loadExtraSubtab = function(sub) {
  var panel = document.getElementById('tab-extra-' + sub);
  if (!panel || panel._loaded || panel._loading) return;
  var ticker = panel.getAttribute('data-ticker');
  if (!ticker) return;
  panel._loading = true;
  var gen = (panel._gen = (panel._gen || 0) + 1);   // [v2.0.8] this flight's token
  fetch('/api/webui/company/' + encodeURIComponent(ticker) +
        '/sections/extra:' + encodeURIComponent(sub) + '?_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(data) {
      panel._loading = false;
      // [v2.0.8] (a) a superseded request renders nothing; (b) a
      // structured _error payload does NOT mark the pane loaded.
      if (gen !== (panel._gen || 0)) return;
      if (data && data._error) {
        panel.innerHTML = '<div class="error">Erro: ' + esc(data._error) + '</div>';
        return;
      }
      panel._loaded = true;
      renderValSubtab('overview', panel, data);
    })
    .catch(function(err) {
      if (gen !== (panel._gen || 0)) return;
      panel._loading = false;
      panel.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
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
  // [v2.2.0.6] the backtest KPIs ride the page grid; the signed
  // classes keep their own green/red (the raw hatch + the module's
  // own cell builder via cls→tone).
  var btCards = kpis.map(function(k) {
    return { label: k.label, value: k.value,
             tone: k.cls === 'pos' ? 'pos' : (k.cls === 'neg' ? 'neg' : '') };
  });
  html += PageGrids.kpis('tools:backtest', btCards);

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
  // [v2.1.14] THE OBJECT-CELL GUARD: a cell payload that arrives as a
  // {text, ...} DICT (a server refactor slip) used to hit String(s)
  // and render "[object Object]" (the Macro Selic/CDI bug's class).
  // Unwrap .text when present — a dict never renders as garbage.
  if (s && typeof s === 'object' && s.text !== undefined) s = s.text;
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
  // Must look numeric: optional sign, optional R$ / US$, optional
  // sign, digit — [v2.1.15] the US$ prefix joins (the Focus externo
  // tables' "US$ -60.000 mi" never matched the R$-only pattern and
  // every negative US$ cell rendered plain — the user's ask: negative
  // numbers must read red on /webui/mercado and every subfolder) and
  // the U+2212 minus reads as a sign too (the app's own signed strings
  // carry it: "−0,23 p.p.").
  if (!/^[\-−+]?\s*(?:US)?\$?\s*[\-−+]?\s*\d/.test(t)) return valEsc(t);
  var isPct = t.indexOf('%') >= 0;
  // [v2.1.15] neg reads the PREFIX before the first digit: any minus
  // (ASCII or U+2212) between the start and the number is negative —
  // "-0,23%" · "R$ -1.289,27 mi" · "US$ -60.000 mi" · "−0,23 p.p." ·
  // "-R$ 45,10" all read red now.
  var _di = t.search(/\d/);
  var neg = (_di > 0 && /[\-−]/.test(t.slice(0, _di))) ||
            t.charAt(0) === '-' || t.charAt(0) === '−' ||
            t.indexOf('R$ -') >= 0 || t.indexOf('-R$') >= 0;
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
  // [v2.1.14] Same object-cell guard as valNumHtml — a dict value
  // unwraps its own .text instead of rendering "[object Object]".
  if (value && typeof value === 'object' && value.text !== undefined) value = value.text;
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
    // [v2.1.15.2] the Diário's split Variação (R$/%/IBOV/SP500) carries
    // a ``tone`` ('pos'|'neg'|'zero') computed off the actual numeric
    // sign — green up, red down, neutral flat. The % formatter's unicode
    // minus would defeat the old signedHtml leading-sign detector, so
    // the tone is explicit (the value wears its own color span).
    var val = valChipHtml(k.chip, k.value);
    if (k.tone) {
      var tc = k.tone === 'pos' ? 'val-pos'
             : (k.tone === 'neg' ? 'val-neg' : 'val-zero');
      val = '<span class="' + tc + '">' + val + '</span>';
    }
    h += '<div class="kpi-card"' + (tip ? ' title="' + valEsc(tip) + '"' : '') + '>' +
         // [v2.1.1 · the ratio rework] the label text rides its own span
         // (.kpi-label-txt): the Painel's wrap-proof KPI label ellipsizes
         // the TEXT and keeps the ⓘ on the same line ("SELIC MERCADO — 12M").
         '<div class="kpi-label"><span class="kpi-label-txt">' + valEsc(k.label) +
         '</span>' +
         (tip ? ' <span class="val-info">ⓘ</span>' : '') + '</div>' +
         '<div class="kpi-value">' + val +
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
      h += '<div class="chart-section fin-chart-card"' +
           (sec.range_default && sec.range_default !== 'all'
             ? ' data-range-default="' + valEsc(String(sec.range_default)) + '"' : '') +
           '><div class="chart-header">' +
           '<div class="reg-title">' + valEsc(sec.title || '') + '</div></div>';
      if (sec.description) h += '<div class="val-desc">' + valEsc(sec.description) + '</div>';
      if (sec.price_range_selector) h += valRangeBarHtml(sec.range_default);
      // [v2.1.9] the índices drift chart's COMPANY SELECTOR (the user's
      // ask: "add a box to select which companies i want from each index
      // to show on the Evolução diária do rank") — every member rides
      // the chart config (the movers visible, the rest hidden); the box
      // flips per-member visibility client-side from the stashed chart.
      if (sec.rank_selector) h += valRankSelHtml(sec.rank_selector);
      // [v2.2.1.5] the chart-less chart section (the honest empty
      // state — one session only): the title + description render, the
      // canvas box does not (nothing to draw, no blank rectangle).
      if (!sec.chart_data) {
        h += '</div>';
        return;
      }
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
// [v2.2.0.3] the server can name the DEFAULT range (the fluxo chart
// boots at 1M — the user's ask): the matching button lands .active and
// the mount applies the same slice a click would.
function valRangeBarHtml(def) {
  // [v2.2.0.10] THE 20A CHIP — the macro windows went 20y (the SGS
  // ODATA backfill carries it), so the bar's own longest named slice
  // follows (Tudo stays the full window — on a 20y series the pair
  // reads the same today, but the named chip stays honest as the
  // window grows or shrinks per series).
  var ranges = [['all', 'Tudo'], ['20y', '20A'], ['10y', '10A'],
                ['5y', '5A'], ['1y', '1A'],
                ['6m', '6M'], ['3m', '3M'], ['1m', '1M']];
  var h = '<div class="val-range-bar">';
  ranges.forEach(function(r) {
    var on = (def && def === r[0]) || (!def && r[0] === 'all');
    h += '<button type="button" class="range-btn' + (on ? ' active' : '') +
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
// [v2.2.0.4] U6 — the slice COMPUTATION lives in _valRangeSlice (the
// click handler and the mount-time default both run the same walk); a
// window whose cutoff is NEWER than every label (a stale DB, a clock
// ahead) now degrades to the range's own TAIL instead of a lone bar —
// the chart never collapses to a sliver under an active range button.
function _valRangeSlice(full, range) {
  // returns {start, end} over full.labels for the range, or null for
  // 'all'/unknown ranges.
  if (!full || !full.labels || !full.labels.length) return null;
  if (range === 'all' || !range) return null;
  var months = { '20y': 240, '10y': 120, '5y': 60, '1y': 12, '6m': 6, '3m': 3, '1m': 1 }[range] || 0;
  if (!months) return null;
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
  var n = full.labels.length;
  // the TAIL FALLBACK size (roughly the range's own trading days —
  // 21/mo): used when no label is in-window at all.
  var tail = Math.min(n, Math.max(1, Math.round(months * 21)));
  var descending = n >= 2 &&
    String(full.labels[0]) > String(full.labels[n - 1]);
  var start = 0, end = n, matched = false;
  if (descending) {
    // newest→oldest: the in-window labels are a PREFIX of the array —
    // cut at the first label older than the cutoff.
    for (var j = 0; j < n; j++) {
      if (String(full.labels[j]) < iso) { end = j; matched = true; break; }
    }
    if (!matched) end = n;                 // everything is in-window
    if (end < 1) end = Math.min(n, tail);   // [v2.2.0.4] the stale-DB tail
  } else {
    for (var i = 0; i < n; i++) {
      if (String(full.labels[i]) >= iso) { start = i; matched = true; break; }
    }
    if (!matched) start = Math.max(0, n - tail);  // [v2.2.0.4] the tail
  }
  return { start: start, end: end };
}

window.valChartRange = function(btn) {
  var card = btn.closest('.chart-section');
  if (!card) return;
  var cv = card.querySelector('canvas');
  if (!cv || !cv._chart || !cv._valFull) return;
  var range = btn.getAttribute('data-range');
  var full = cv._valFull;
  var se = _valRangeSlice(full, range);
  var start = se ? se.start : 0;
  var sliceEnd = se ? se.end : full.labels.length;
  var chart = cv._chart;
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
          // [v2.2.0] the heat cell's own `cls` (the heat-null hatch
          // treatment rides it — a null source month must never read
          // like a zero month).
          h += '<td class="val-heat' +
               (cell.cls ? ' ' + valEsc(String(cell.cls)) : '') + '"' +
               ' style="background:' + safeColor(cell.bg) +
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
    var pillThCls = {};
    (sec.rows || []).forEach(function(row) {
      (row || []).forEach(function(cell, ci) {
        if (cell && typeof cell === 'object' && (cell.pill || cell.prov)) pillCols[ci] = true;
      });
    });
    // [v2.2.0.2] THE PILL COLUMNS SHRINK TO FIT — the user's
    // vol-implícita report ("tipo column is huge in width"): the
    // table's AUTO layout distributed the leftover width evenly,
    // bloating the pill columns with dead whitespace (and pushing
    // the total past the container → the bottom scrollbar). The pill
    // columns now carry their own class on BOTH sides: the header and
    // every pill cell get th-pill/val-pill-cell, and the CSS collapses
    // them to content width (the classic width:1% shrink-to-fit).
    Array.prototype.forEach.call((sec.columns || []), function(c, ci) {
      if (pillCols[ci]) pillThCls[ci] = true;
    });
    // [v2.1.15.9] CENTERED columns — the user's Opções Histórico ask
    // ("now centralize data on columns, nº of calls and nº of puts"):
    // the server marks the cells {center: true}; the header reads
    // th-ctr (centered, the same alignment the data wears below it —
    // the th-num/th-ctr pair never reads diagonally).
    var ctrCols = {};
    (sec.rows || []).forEach(function(row) {
      (row || []).forEach(function(cell, ci) {
        if (cell && typeof cell === 'object' && cell.center) ctrCols[ci] = true;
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
      var cls = (ci > 0 && !pillCols[ci] && !ctrCols[ci]
                 ? 'th-num' : (ctrCols[ci] ? 'th-ctr' : ''));
      if (sec.sortable) cls += ' val-sortable';
      // [v2.2.0.2] the pill column's header joins the shrink-to-fit
      if (pillThCls[ci]) cls += ' th-pill';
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
        // [v2.2.1.2] A SORTABLE plain header carries the arrow span
        // too (the company Extra tables' own ask: "make the tables
        // sortable" — the arrow lives in its own span so initValTable
        // Sort's textContent rewrite never clobbers the label).
        h += '<th' + (cls ? ' class="' + cls.trim() + '"' : '') + '>' +
             valEsc(String(c)) +
             (sec.sortable ? '<span class="th-arrow"></span>' : '') +
             '</th>';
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
          // [v2.1.14] The cell's OWN tooltip rides the td too (the
          // flat {text, chip, tooltip} shape the Macro Selic/CDI rows
          // now ship — the unit-column fold's daily-rate note never
          // rendered before because this branch dropped it).
          var ctip = cell.tooltip || '';
          h += '<td' + (ci > 0 ? ' class="val-val"' : '') +
               (ctip ? ' title="' + valEsc(ctip) + '"' : '') + '>' +
               valChipHtml(cell.chip, cell.text) +
               (ctip ? ' <span class="val-info">ⓘ</span>' : '') + '</td>';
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
          // [v2.2.0] F2-B — a malformed `lines` (a string instead of
          // a list) must never reach .forEach (String has none — the
          // whole section render would throw); the validator reports
          // it, the renderer survives it.
          (Array.isArray(cell.lines) ? cell.lines : []).forEach(function(ln) {
            rfH += '<div class="rf-line">' + valEsc(String(ln)) + '</div>';
          });
          if (cell.analysis) {
            rfH += '<div class="rf-analysis">' + valEsc(cell.analysis) + '</div>';
          }
          h += rfH + '</td>';
        } else if (cell && typeof cell === 'object' && cell.band) {
          // [v2.1.15.8] BAND CELLS — the Opções Evolução Histórico's
          // BANDA ±2σ column (the table's LAST).
          // [v2.1.15.9] THE USER'S READ on the .8 fold: "the last
          // column still out of bounds from the screen and it is with
          // double line with UB R$ 45,67 / LB R$ 40,01 … the last
          // chars i cant see and its double lined" — the .8 cell wore
          // white-space: normal + overflow-wrap: anywhere and TWO
          // stacked divs, so the ONLY wrappable column in a 9-column
          // table absorbed the whole width squeeze (the two-line fold
          // and mid-number breaks). The band now renders ONE nowrap
          // line, right-aligned mono.
          // [v2.2.0] TWO more fixes on the same column: (a) the .9
          // overflow-x: auto on the section never actually applied —
          // .val-cat's overflow: hidden (rounded corners, declared
          // later at the same specificity) clipped instead of
          // scrolling; the new .val-cat.val-collapse rule makes the
          // collapsed sections scroll for real (app.css); (b) the
          // line goes COMPACT — the R$ unit rides the column header
          // ("Banda ±2σ (R$)"), so "UB 45,67 · LB 40,01" fits a
          // laptop width with no scroll at all.
          var bdTip = cell.tooltip || '';
          // [v2.2.0] F2-C — a malformed band (a string instead of a
          // list) must degrade to its String() read, never crash the
          // section (the validator reports it; the renderer survives
          // it — the contract's "violation, not exception" promise).
          var bdList = Array.isArray(cell.band) ? cell.band : [];
          h += '<td class="val-val op-band-cell"' +
               (bdTip ? ' title="' + valEsc(bdTip) + '"' : '') + '>' +
               '<span class="op-band-line">' +
               bdList.map(function(bln) {
                 return valEsc(String(bln));
               }).join(' · ') + '</span></td>';
        } else if (cell && typeof cell === 'object' && cell.heat &&
                   typeof cell.heat.bg === 'string') {
          // [v2.2.0.1] HEAT CELLS — the user's spreadsheet conditional
          // format on a TABLE column (the opções ask: Coberta /
          // Descoberta / Titulares / Lançadores read min → light red 3,
          // p50 → light yellow, max → dark green 1): the server ships
          // the ramped {bg, color} pair, the cell paints its WHOLE
          // background (the Google Sheets look, not a chip) and keeps
          // its right-aligned mono number. The heat key must be a
          // {bg, color} object — a malformed payload renders plain.
          var hHeat = cell.heat || {};
          var hTip = cell.tooltip || '';
          var hTxt = cell.text;
          if (hTxt && typeof hTxt === 'object' && hTxt.text !== undefined) {
            hTxt = hTxt.text;
          }
          h += '<td class="val-val op-heat-cell"' +
               ' style="background:' + safeColor(hHeat.bg) +
               (typeof hHeat.color === 'string'
                 ? ';color:' + safeColor(hHeat.color) : '') + '"' +
               (hTip ? ' title="' + valEsc(hTip) + '"' : '') + '>' +
               valNumHtml(hTxt == null ? '—' : String(hTxt)) + '</td>';
        } else if (cell && typeof cell === 'object' && cell.pill) {
          // [v1.26.1] Colored pill cells — the Insiders cargo/tipo
          // vocabulary (each value its own color, stable across the
          // Movimentações / Por Cargo / Por Tipo subtabs). The color
          // rides inline (server palette, single source of truth); the
          // soft background is the same hue at ~8% alpha (hex "14").
          // [v2.2.0.2] the cell carries val-pill-cell so the CSS can
          // shrink the pill COLUMN to its content (the "tipo column
          // is huge in width" report).
          var ptip = cell.tooltip || '';
          h += '<td class="val-pill-cell"><span class="ins-pill" style="border-color:' + safeColor(cell.pill) +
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
          // [v2.1.14] Same object-cell guard: a nested {text,...} payload
          // (the pre-v2.1.14 Macro Selic/CDI rows) unwraps instead of
          // rendering "[object Object]" — the branch is defense for
          // every older payload still in a cache.
          var ctext = cell.text;
          if (ctext && typeof ctext === 'object' && ctext.text !== undefined) {
            ctext = ctext.text;
          }
          // [v1.26.1] Optional link cell (the Proventos IPE announcements
          // date opens the CVM PDF) — renders as a same-tab-safe external
          // anchor; the tooltip stays on the td like every other col-0.
          // [v2.1.15] the value text rides valNumHtml — a negative
          // {text, tooltip} cell (the macro/juros family's own shape)
          // rendered plain before: the object branch bypassed the
          // number coloring the plain-string cells get.
          var inner = valNumHtml(ctext == null ? '—' : String(ctext));
          // [v2.1.15.8] CLS VALUE CELLS — a server-named class wraps
          // the value (the Opções Histórico's Nº Calls green / Nº
          // Puts red — the user's corrected ask: the colors live on
          // the count columns, not folded under the Data cell). The
          // class name validates against the safe vocabulary (letters,
          // digits, dashes, spaces) so a payload can never inject
          // arbitrary markup through it.
          if (cell.cls && /^[a-zA-Z0-9 _-]+$/.test(String(cell.cls))) {
            inner = '<span class="' + valEsc(String(cell.cls)) + '">' +
              inner + '</span>';
          }
          if (cell.link && typeof cell.link === 'string' &&
              cell.link.indexOf('\\') < 0 &&
              (/^https?:\/\//i.test(cell.link) ||
               // [v2.2.0] F3 — RELATIVE LINKS RENDER TOO: the server
               // contract accepts site-relative paths but the client
               // only anchored http(s)://, so a valid /webui/carteira
               // link rendered as dead text. A leading "/" now anchors
               // same-origin, SAME TAB (in-app navigation — the ↗ and
               // target=_blank stay external-only); protocol-relative
               // "//host/path" URLs stay REJECTED (never hand the
               // renderer an open origin).
               // [v2.2.0.1] F5 — a backslash is REJECTED OUTRIGHT
               // before the pattern test: browsers read "/\\evil"
               // as "//evil" in special schemes (the bypass the
               // validator now names; the renderer never anchors it).
               /^\/[^/]/.test(cell.link))) {
            var _isExt = /^https?:\/\//i.test(cell.link);
            inner = '<a href="' + valEsc(cell.link) + '"' +
                    (_isExt ? ' target="_blank" rel="noopener"' : '') +
                    '>' + inner + (_isExt ? ' ↗' : '') + '</a>';
          }
          // [v2.0.15] DETAIL columns (ci > 0) get the Red-Flags detail
          // treatment: the old branch rendered {text, tooltip} cells
          // with the tooltip DROPPED (title/ⓘ applied to column 0 only)
          // and, as the table's LAST column, under the td:last-child
          // rule's `white-space: nowrap` + right-align — a long detail
          // text became a single horizontal-scrolling line pushed to
          // the far right (the user's exact 2.0.14 complaint). Detail
          // cells now wrap, left-align and CARRY their tooltip.
          // [v2.2.0] G1 — THE FOLD TEST IS THE CELL'S OWN SHAPE: a mere
          // `tooltip` no longer routes a numeric cell into the wrapped
          // left-aligned detail treatment (the .9 renderer made a
          // {text, center, tooltip} Fees cell left-align under a
          // CENTERED header — the diagonal again). Only the actual
          // detail shapes (lines / analysis) fold; a simple tooltip
          // now rides ANY column with the cell's own alignment.
          if (ci > 0 && tip && (cell.lines || cell.analysis)) {
            h += '<td class="rf-lines-cell" title="' + valEsc(tip) + '">' +
                 inner + ' <span class="val-info">ⓘ</span></td>';
          } else {
            // [v2.1.15.9] mistral F2 — the .8 {text, cls} count cells
            // rendered a BARE <td>: left-aligned data under a
            // right-aligned th-num header (the exact diagonal the
            // v1.6 header rule exists to prevent — .7's plain-string
            // columns were val-val). Numeric object cells now wear
            // their alignment class: val-ctr when the server marked
            // {center: true} (the user's "centralize nº calls/nº
            // puts" ask), val-val (right, mono) otherwise.
            var tdCls = ci > 0
              ? (cell.center ? 'val-ctr' : 'val-val') : '';
            h += '<td' + (tdCls ? ' class="' + tdCls + '"' : '') +
                 (tip ? ' title="' + valEsc(tip) + '"' : '') + '>' +
                 inner +
                 (tip ? ' <span class="val-info">ⓘ</span>' : '') + '</td>';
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
    // [v2.2.0.4] U6 — the server's DEFAULT RANGE is baked into the
    // CONFIG before the chart mounts (the v2.2.0.3 code mounted the
    // FULL window first and sliced after; any post-mount hiccup left
    // the full year on screen under the active 1M button — the user's
    // report). The slice is the same _valRangeSlice walk a click runs;
    // the stash itself stays pristine (the mount copy is a new cfg).
    var _rdWrap = cv.closest('.chart-section');
    var _rd = _rdWrap ? _rdWrap.getAttribute('data-range-default') : null;
    if (_rd && _rd !== 'all' && cv._valFull && cv._valFull.labels.length) {
      var _se = _valRangeSlice(cv._valFull, _rd);
      if (_se) {
        cfg = {
          type: cfg.type,
          options: cfg.options,
          data: {
            labels: cv._valFull.labels.slice(_se.start, _se.end),
            datasets: (cfg.data.datasets || []).map(function(ds, di) {
              var d = {};
              for (var k in ds) d[k] = ds[k];
              d.data = (cv._valFull.data[di] || ds.data || [])
                .slice(_se.start, _se.end);
              return d;
            })
          }
        };
      }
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
    // [v2.2.0] THE CROSSING SEGMENT WEARS YELLOW (the user's ask on
    // the fluxo por investidor cumulatives: "when going from positive
    // to negative or from negative to positive use color yellow
    // instead of green or red") — a segment whose endpoints disagree
    // about the sign is the TURN itself; painting it by its end point
    // hid exactly the moment the walk flipped. signCross overrides the
    // default amber.
    if (d.signLine) {
      var _sp = d.signPos || '#22c55e', _sn = d.signNeg || '#ef4444',
          _sc = d.signCross || '#eab308';
      d.segment = { borderColor: function(ctx) {
        var y0 = (ctx.p0 && ctx.p0.parsed) ? ctx.p0.parsed.y : null;
        var y1 = (ctx.p1 && ctx.p1.parsed) ? ctx.p1.parsed.y : null;
        if (y1 === null || y1 === undefined || isNaN(y1)) return _sp;
        var n0 = (y0 !== null && y0 !== undefined
                   && !isNaN(y0) && y0 < 0);
        return (n0 !== (y1 < 0)) ? _sc
             : ((y1 < 0) ? _sn : _sp);
      } };
      delete d.signLine; delete d.signPos; delete d.signNeg;
      delete d.signCross;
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
    // [v2.2.1.4] DUAL-AXIS LINES (the Extra evolution charts — the
    // family's Σ Vol. on the left, the Último on the right): a dataset
    // carrying yAxisID 'y1' now finds its scale actually defined (the
    // old renderer silently ignored it and Chart.js threw the dataset
    // onto the single y axis — two magnitudes, one scale, one of them
    // unreadable). The right axis keeps the theme; position 'right'.
    var _hasY1 = (cd.data.datasets || []).some(function(d) {
      return d && d.yAxisID === 'y1';
    });
    if (_hasY1 && type !== 'pie' && type !== 'doughnut') {
      options.scales.y1 = {
        position: 'right',
        grid: { drawOnChartArea: false },
        ticks: { color: th.text }
      };
    }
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
  if (data.kpis && data.kpis.length) html += PageGrids.kpis(panel.id, data.kpis);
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
  // [v2.2.0.7] openai U7 — the mensal year summary rides the page
  // grid now (the one KPI row the v2.2.0.6 sweep missed). The key
  // carries the pane's own identity + the year (the summary is the
  // year's own read).
  var gridKey = 'company:prov-mensal-' + year;
  var cells = [];
  function kpi(label, val, tip) {
    cells.push({ label: label, value: val, tooltip: tip || '' });
  }
  kpi('Total no ano', valEsc(ys.total_br || '—'),
      'Total distribuído por ação no ano (por data-ex).');
  kpi('Eventos', valEsc(String(ys.events != null ? ys.events : '—')),
      'Eventos com valor por ação no ano.');
  kpi('Melhor mês',
     (ys.best_month ? valEsc(ys.best_month.label + ' · ' + ys.best_month.br)
       : '<span class="muted">—</span>'),
     'O mês que mais distribuiu no ano.');
  var h = PageGrids.kpis(gridKey, cells.concat([{
    label: 'Yield no ano', raw: true,
    value: (ys.yield && ys.yield.text
      ? valChipHtml(ys.yield.chip, ys.yield.text)
      : '<span class="muted">—</span>'),
    tooltip: 'Yield no ano = total ÷ fechamento de 31/12.'
  }]));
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
  // [v2.1.15] deepseek 3 — a unit-combine rate carries the LOUD ⚠: the
  // 1 ON + 1 PN assumption is a footnote no longer (TAEE11/KLBN11's
  // true 1+2 shape reads ~33% low and the cell itself must say so).
  var uflag = e.unit_composed
    ? ' <span class="cart-flag" title="' + valEsc(
        'Composição assumida 1 ON + 1 PN — B3 sem a linha da própria UN. ' +
        'No formato 1 ON + 2 PN (TAEE11, KLBN11) o valor real é MAIOR — ' +
        'confira a linha da UN quando a B3 publicar.') + '">⚠️</span>'
    : '';
  if (c && c.bg) {
    return '<span class="dpa-chip" style="background:' + safeColor(c.bg) +
      ';color:' + safeColor(c.color) + '" title="Faixa de valor (DPA): ' +
      valEsc(c.range || '') + '">' + provFmtRate(e.rate) + '</span>' + uflag;
  }
  return provFmtRate(e.rate) + uflag;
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
    // [v2.1.15.8] the SOURCE pill (mistral's v2.1.7 review, the
    // roadmap's "Source filter on the company Histórico"): what each
    // source alone knows — the B3 provents API rows vs the DDM agenda
    // rows the merge brought in.
    if (st.source && st.source !== 'all' &&
        (e.source || 'b3') !== st.source) return false;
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
      ? { type: 'all', year: 'all', source: 'all', sortKey: saved.sortKey,
          sortDir: saved.sortDir }
      : { type: 'all', year: 'all', source: 'all', sortKey: 'ex_date', sortDir: -1 };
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
  html += '</div>';
  // [v2.1.15.8] the SOURCE pills (mistral's v2.1.7 review): Todas ·
  // B3 · Agenda over the events' own `source` — a client-side filter,
  // rendered only when BOTH sources actually have rows (a one-source
  // book needs no filter — the pill row would say "Todas (12) · B3
  // (12)" for nothing).
  var sc = data.source_counts || {};
  if (sc.b3 && sc.ddm) {
    html += '<div class="prov-pills"><span class="prov-source-label">Fonte:</span>' +
            '<button class="prov-pill' + (st.source === 'all' ? ' active' : '') +
            '" data-prov-source="all">Todas (' + evs.length + ')</button>' +
            '<button class="prov-pill' + (st.source === 'b3' ? ' active' : '') +
            '" data-prov-source="b3">B3 (' + sc.b3 + ')</button>' +
            '<button class="prov-pill' + (st.source === 'ddm' ? ' active' : '') +
            '" data-prov-source="ddm">Agenda (' + sc.ddm + ')</button></div>';
  }
  html += '<select class="prov-year" data-prov-year>' + provYearOptions(data, st.year) + '</select></div>';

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
    // [v2.1.15.8] the SOURCE pill — the same one-render contract the
    // type pills ride.
    var sp = t.closest('[data-prov-source]');
    if (sp) {
      panel._provState.source = sp.getAttribute('data-prov-source');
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
  // [v2.2.1.5] FIVE subtabs — visao_geral · trajetoria · risco_retorno
  // · demonstracoes · red_flags (the Financeiro split: each pane owns
  // its own scoped payload — see _build_overview's view sets).
  if (sub === 'trajetoria') {
    var tjPanel = document.getElementById('tab-fin-trajetoria');
    if (!tjPanel || tjPanel._loaded) return;
    var tjTicker = tjPanel.getAttribute('data-ticker');
    if (!tjTicker) return;
    tjPanel._loaded = true;
    initFinTrajetoria(tjTicker);
    return;
  }
  if (sub === 'risco_retorno') {
    var rrPanel = document.getElementById('tab-fin-risco-retorno');
    if (!rrPanel || rrPanel._loaded) return;
    var rrTicker = rrPanel.getAttribute('data-ticker');
    if (!rrTicker) return;
    rrPanel._loaded = true;
    initFinRiscoRetorno(rrTicker);
    return;
  }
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
        if (data.kpis && data.kpis.length)
          html += PageGrids.kpis(rfPanel.id, data.kpis);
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
    // [v2.2.0.4] the rerun is ROOT-SCOPED: the pre-flight card now
    // lives in TWO hosts (the Sync page's #preflight-panel and the
    // side panel's 🩺 Diagnóstico view) — the rerun re-fetches into
    // the host the CLICKED button belongs to (closest
    // [data-preflight-root]), never the page's by fixed id.
    var rerun = e.target && e.target.closest ? e.target.closest('.pf-rerun') : null;
    if (rerun) {
      var pfRoot = rerun.closest('[data-preflight-root]')
        || document.getElementById('preflight-panel');
      if (pfRoot && typeof htmx !== 'undefined') {
        pfRoot.innerHTML = '<div class="loading">Executando diagnóstico…</div>';
        htmx.ajax('GET', '/api/webui/preflight/panel', pfRoot);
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

// ── [v2.2.0.3] THE SIDE PANEL — the four-section right drawer ──────────
// The user's SD.Next ask, refined by the four reviews (openai's PanelHost,
// deepseek's one-panel-three-modes, minimax's #panel sketch, mistral's
// WebDrawer): the topbar's ⚙️ opens ONE right drawer hosting the four
// management surfaces under one interaction grammar —
//   🔄 Sincronização · 🛠️ Global · 🔧 Gerenciar Painel · 📜 Log —
// a vertical rail at the left (SD.Next's 14em tab-nav, compact), the
// active section's body at the right, the section persisted in
// localStorage. 🛠️ Global and 🔧 Gerenciar Painel never show everything
// at once: subsection chips (the user's own ask) filter to one family,
// the settings search still greps EVERY section (SD.Next's
// doSettingsSearch: typing overrides the chip view). The shell owns
// scrim/ESC/scroll-lock/focus-restore; each section owns its data
// lifecycle; openai's rule — closing the panel never cancels a job.
var _sidePanelInitDone = false;

function initSidePanel() {
  var panel = document.getElementById('side-panel');
  if (!panel || _sidePanelInitDone) return;
  _sidePanelInitDone = true;

  var scrim = document.getElementById('sidepanel-scrim');
  var toggle = document.getElementById('sidepanel-toggle');
  var closeBtn = document.getElementById('sidepanel-close');
  var nav = document.getElementById('side-panel-nav');

  window._sidePanel = { open: false, sec: 'sync' };

  // [v2.2.0.9] 'tx' — the ➕ Transação section joins the rail right
  // after 'mov' (the Movimentação pattern: the section element ids
  // follow sp-sec-<id> in base.html; the rail button is carteira-only).
  // [v2.2.0.10] 'assets' — the ⭐ Observados & Cadastro section (the
  // old ⚙️ Gerenciar modal, retired into the panel — the user's ask).
  // [v2.2.1.8] 'market' — the 🌐 Alertas de mercado rules' own main
  // tab (they left 🛠️ Global at the user's ask; not page-scoped).
  // [v2.2.1.12] the rail order follows base.html — 🔧 Gerenciar
  // Painel right after 🛠️ Global (the user's ask).
  var SECS = ['sync', 'global', 'manage', 'market', 'grids', 'mov', 'tx',
              'assets', 'alerts', 'sim', 'log'];
  var SAVE_KEY = 'webui_side_panel_sec';

  // [v2.2.0.8] PER-PAGE SECTION VISIBILITY — the rail's own buttons
  // can carry data-sp-page="dashboard"|"carteira": the section only
  // belongs to that page (the user's ask: 🔧 Gerenciar Painel opens
  // only from the Painel; ➕ Movimentação only from the Carteira).
  // Runs at boot + on every htmx content swap (the shell persists
  // across swaps — the page class under it changes).
  function pageClassNow() {
    if (document.querySelector('.page-dashboard')) return 'dashboard';
    if (document.querySelector('.page-carteira')) return 'carteira';
    return '';
  }
  function syncSpNav() {
    var page = pageClassNow();
    Array.prototype.forEach.call(
      nav.querySelectorAll('.sp-nav-btn'), function(b) {
        var want = b.getAttribute('data-sp-page');
        // [v2.2.0.9] the EXCLUSION twin — data-sp-not-page hides the
        // button on ONE page (🧩 Gerenciar Grid: the Painel has no
        // page grids, the user's ask — it only shows on its own pages)
        var not = b.getAttribute('data-sp-not-page');
        b.hidden = !!(not && not === page) || !!(want && want !== page);
      });
    // the ACTIVE section may no longer belong to this page (a
    // Painel→Carteira swap with 🔧 active) — fall back to 🔄 WITHOUT
    // persisting (the saved section stays whatever the user chose)
    var act = nav.querySelector('.sp-nav-btn.is-active');
    if (act && act.hidden) {
      SECS.forEach(function(s) {
        var el = document.getElementById('sp-sec-' + s);
        if (el) el.hidden = s !== 'sync';
      });
      Array.prototype.forEach.call(nav.querySelectorAll('.sp-nav-btn'),
        function(b) {
          var on = b.getAttribute('data-sp-sec') === 'sync';
          b.classList.toggle('is-active', on);
          b.setAttribute('aria-selected', on ? 'true' : 'false');
        });
      window._sidePanel.sec = 'sync';
      ensureSection('sync');
    }
  }

  // ── the page-scroll lock (the v2.0.19 syslog lesson: TWO scrollbars
  // side by side read odd on Windows' classic bars — one scrollbar at a
  // time, the panel's own) ──
  function lockPageScroll() {
    var de = document.documentElement;
    if (de._spScrollLocked) return;
    var sw = window.innerWidth - de.clientWidth;
    de._spScrollLocked = true;
    de._spPrevPad = de.style.paddingRight || '';
    de.style.paddingRight = (sw > 0 ? sw + 'px' : '');
    document.body.style.overflow = 'hidden';
  }
  function unlockPageScroll() {
    var de = document.documentElement;
    if (!de._spScrollLocked) return;
    de._spScrollLocked = false;
    de.style.paddingRight = de._spPrevPad || '';
    document.body.style.overflow = '';
  }

  // ── lazy section boots (each section fetches on first activation) ──
  var booted = {};
  function ensureSection(sec) {
    if (booted[sec]) return;
    booted[sec] = true;
    if (sec === 'sync') bootSyncSection();
    if (sec === 'global') bootGlobalSection();
    // [v2.2.1.8] the 🌐 market-rules' own tab (left 🛠️ Global — the
    // user's ask: its own main tab on the settings right sidebar).
    if (sec === 'market') bootMarketSection();
    if (sec === 'manage') bootManageSection();
    // [v2.2.0.8] U8 — the grids section boots through renderManager
    // (the BODY render), NEVER openManager: openManager opens THIS
    // panel (window.__spOpen), so the v2.2.0.7 openManager→spOpen→
    // ensureSection→openManager chain rendered the manager twice and
    // fired two settings GETs.
    if (sec === 'grids' && typeof PageGrids !== 'undefined'
        && PageGrids.renderManager) PageGrids.renderManager();
    // 'mov' — the ➕ Movimentação form is static markup (the carteira
    // boot owns its wiring); nothing to fetch on activation.
    // [v2.2.0.10] 'assets' — the ⭐ Observados & Cadastro body renders
    // through the carteira boot's own renderer (the modal's renderManage,
    // exposed as window.__cartManageRender — the bootManageSection
    // pattern for a client-rendered body). Off the Carteira the section
    // never activates (the rail button is carteira-only).
    if (sec === 'assets' && typeof window.__cartManageRender === 'function')
      window.__cartManageRender();
    // [v2.2.0.12] the 🔔 alertas + 🧪 simular sections — the same
    // client-rendered-body pattern the assets section owns (the
    // carteira boot's own renderers, reached through the global
    // bridges; carteira-only — the rail buttons hide elsewhere).
    if (sec === 'alerts' && typeof window.__cartAlertsRender === 'function')
      window.__cartAlertsRender();
    if (sec === 'sim' && typeof window.__cartSimRender === 'function')
      window.__cartSimRender();
  }

  // [v2.2.0.7] THE PROGRAMMATIC DOOR — every 🔧 on every page opens
  // this panel (the user's ask: "instead of box that opens lets make
  // all 🔧 Gerenciar Grid, open right side bar like ⚙️ Configurações,
  // including 🔧 Gerenciar Painel")
  window.__spOpen = function(sec) { openPanel(sec); };
  // [v2.2.0.8] the CLOSE twin (the Movimentação panel form's
  // cancel/save closes the drawer — the old dialog's m.close()).
  window.__spClose = function() { closePanel(); };

  function setSection(sec) {
    if (SECS.indexOf(sec) < 0) sec = 'sync';
    // [v2.2.0.8] a page-scoped section never activates off its page
    // (a saved 'manage' landing on the Carteira falls back to 🔄).
    // [v2.2.0.9] G6 — a page-scoped fallback must not PERSIST: the old
    // take wrote the fallback 'sync' to localStorage, so a Painel
    // user whose saved tab was 🔧 lost it the moment a Carteira load
    // bounced — the fallback shows 🔄 WITHOUT overwriting the choice
    var _want = nav.querySelector('.sp-nav-btn[data-sp-sec="' + sec + '"]');
    var fellBack = false;
    if (_want && _want.hidden) { sec = 'sync'; fellBack = true; }
    var prev = window._sidePanel.sec;
    // THE LIFECYCLE RIDES EVERY SWITCH — including a re-open on the
    // SAME section (the early return below only skips the DOM churn;
    // the caught bug: re-opening the panel on 📜 left the SSE off
    // because the hook was skipped as "no change").
    // the leaving section's lifecycle: the log feed degrades to poll
    if (prev === 'log' && sec !== 'log' && _syslogFeed) _syslogFeed.deactivate();
    if (sec === 'log' && _syslogFeed) _syslogFeed.activate();
    // [v2.2.0.13] leaving the 🧪 sim section invalidates its standing
    // read (the live cadence stops; the generation fence rises — a
    // late response can never repaint into another section's body).
    if (prev === 'sim' && sec !== 'sim' &&
        typeof window.__cartSimInvalidate === 'function')
      window.__cartSimInvalidate();
    if (prev === sec && booted[sec]) {
      // [v2.2.0.9] the same-section RE-OPEN: the body can be STALE — the
      // page under the panel changed while it was closed (the manager
      // kept the LAST page's views; refreshManager repaints on the
      // null signature)
      if (sec === 'grids' && typeof PageGrids !== 'undefined' &&
          PageGrids.refreshManager) PageGrids.refreshManager();
      // [v2.2.0.11] openai P1-1 — the ⭐ assets body's own re-open
      // twin: the observados/cadastro state (st.watchlist/tickers)
      // can be stale from the LAST page's boot — a backup restore or
      // a directory reload while the drawer was closed left the old
      // HTML. The render is idempotent (fresh read + fresh binds).
      if (sec === 'assets' &&
          typeof window.__cartManageRender === 'function')
        window.__cartManageRender();
      // [v2.2.0.12] the same-section re-open twins — the alertas list
      // and the simulator's form/results re-render on a drawer re-open
      // (the scope/data may have moved while it was closed).
      if (sec === 'alerts' &&
          typeof window.__cartAlertsRender === 'function')
        window.__cartAlertsRender();
      if (sec === 'sim' &&
          typeof window.__cartSimRender === 'function')
        window.__cartSimRender();
      if (sec === 'global' && booted.global
          && bootGlobalSection._rev !== (window.__settingsRev || 0)
          && bootGlobalSection._refresh) bootGlobalSection._refresh();
      return;
    }
    window._sidePanel.sec = sec;
    Array.prototype.forEach.call(nav.querySelectorAll('.sp-nav-btn'), function(b) {
      var on = b.getAttribute('data-sp-sec') === sec;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    SECS.forEach(function(s) {
      var el = document.getElementById('sp-sec-' + s);
      if (el) el.hidden = s !== sec;
    });
    try {
      // [v2.2.0.9] G6 — a page-scoped fallback shows 🔄 without
      // overwriting the saved choice (see the fellBack note above)
      if (!fellBack) localStorage.setItem(SAVE_KEY, sec);
    } catch (err) { /* private mode */ }
    ensureSection(sec);
    // [v2.2.0.9] switching TO grids from another section: ensureSection
    // bails when booted — the body can still hold another page's views
    // (the same staleness the re-open branch above fixes)
    if (sec === 'grids' && booted.grids && typeof PageGrids !== 'undefined' &&
        PageGrids.refreshManager) PageGrids.refreshManager();
    // [v2.2.0.11] openai P1-1 — the assets twin: switching TO the
    // section after the first boot re-renders (the boot's data may
    // have moved under it — the same-refresh contract grids owns).
    if (sec === 'assets' && booted.assets &&
        typeof window.__cartManageRender === 'function')
      window.__cartManageRender();
    // [v2.2.0.12] the switching-to twins (the grids section's own
    // staleness contract).
    if (sec === 'alerts' && booted.alerts &&
        typeof window.__cartAlertsRender === 'function')
      window.__cartAlertsRender();
    if (sec === 'sim' && booted.sim &&
        typeof window.__cartSimRender === 'function')
      window.__cartSimRender();
    // [v2.2.0.4] openai F6 — the STALE check on (re)activation: another
    // surface saved since this section last loaded (the revision
    // bumped) — refetch now, PRESERVING unsaved edits (the panel and
    // the Configurações page can never silently disagree again).
    if (sec === 'global' && booted.global
        && bootGlobalSection._rev !== (window.__settingsRev || 0)
        && bootGlobalSection._refresh) {
      bootGlobalSection._refresh();
    }
  }

  var lastFocus = null;
  // [v2.2.0.4] openai F5 — the closed panel is INERT: the v2.2.0.3
  // drawer only slid off-screen (transform), so its controls stayed
  // in the tab order and screen readers kept reading it. `inert`
  // removes it from focus + the a11y tree wholesale; aria-hidden
  // carries the belt-and-suspenders pair for older engines.
  function setPanelInert(on) {
    try {
      if (on) { panel.setAttribute('aria-hidden', 'true'); panel.inert = true; }
      else { panel.removeAttribute('aria-hidden'); panel.inert = false; }
    } catch (err) { /* inert unsupported — the aria pair still lands */ }
  }
  function openPanel(sec) {
    if (window._sidePanel.open) {
      if (sec) setSection(sec);
      return;
    }
    lastFocus = document.activeElement;
    window._sidePanel.open = true;
    setPanelInert(false);
    panel.classList.add('open');
    if (scrim) scrim.hidden = false;
    lockPageScroll();
    setSection(sec || window._sidePanel.sec);
    if (toggle) toggle.setAttribute('aria-expanded', 'true');
    // openai F5 — the focus MOVES INTO the drawer (the close button,
    // the first control of the head); closePanel restores it.
    if (closeBtn) { try { closeBtn.focus(); } catch (err) { /* noop */ } }
  }
  function closePanel() {
    if (!window._sidePanel.open) return;
    window._sidePanel.open = false;
    panel.classList.remove('open');
    if (scrim) scrim.hidden = true;
    unlockPageScroll();
    setPanelInert(true);
    if (window._sidePanel.sec === 'log' && _syslogFeed) _syslogFeed.deactivate();
    if (toggle) toggle.setAttribute('aria-expanded', 'false');
    if (lastFocus && lastFocus.focus) { try { lastFocus.focus(); } catch (err) { /* gone */ } }
  }

  if (toggle) toggle.addEventListener('click', function(ev) {
    // [v2.2.0.12] THE UNSEEN-ERROR BADGE'S DOOR (the user's report:
    // "when i click on ⚙️ it doesnt show from where") — a click on the
    // ⚙️ while the red badge is lit opens the panel straight on 📜 Log
    // do sistema (the badge's own source; the click that came from the
    // badge itself is handled above, this is the whole-button click)
    // and clears it the moment the log is on screen. A click on the
    // badge rides the badge's own listener (stopPropagation) — the
    // plain toggle behavior stands.
    if (!window._sidePanel.open) {
      var unseen = (typeof window.__syslogUnseenErrors === 'function')
        ? window.__syslogUnseenErrors() : 0;
      openPanel(unseen > 0 ? 'log' : undefined);
    } else {
      closePanel();
    }
  });
  if (closeBtn) closeBtn.addEventListener('click', closePanel);
  if (scrim) scrim.addEventListener('click', closePanel);
  // [v2.2.0.8] the per-page rail visibility — boot + every content
  // swap (the shell persists; the page class under it changes)
  syncSpNav();
  document.body.addEventListener('htmx:afterSettle', syncSpNav);
  // the closed panel starts inert (the drawer lives in every page's
  // DOM — its buttons must never answer Tab before it opens).
  setPanelInert(true);
  document.addEventListener('keydown', function(e) {
    // [v2.2.0.4] mistral F4 — a modal that OWNS the key wins: the
    // v2.2.0.3 handler closed the panel TOO when the user pressed
    // ESC over the ⚙️ Gerenciar modal (the dialog's own cancel is the
    // default action, which runs AFTER the keydown listeners — a
    // defaultPrevented check can't see it; an open <dialog> query
    // can).
    if (e.key === 'Escape' && window._sidePanel.open) {
      if (document.querySelector('dialog[open]')) return;
      closePanel();
    }
    // [v2.2.0.4] openai F5 — the focus TRAP: while the drawer is open,
    // Tab wraps inside it (the page behind is not inert, so an
    // untrapped Tab would walk into it and vanish from the drawer).
    if (e.key === 'Tab' && window._sidePanel.open) {
      var focusables = panel.querySelectorAll(
        'button:not([disabled]), [href], input:not([disabled]), ' +
        'select:not([disabled]), textarea:not([disabled]), ' +
        '[tabindex]:not([tabindex="-1"])');
      var visible = [];
      Array.prototype.forEach.call(focusables, function(el) {
        if (el.offsetParent !== null || el === document.activeElement)
          visible.push(el);
      });
      if (!visible.length) return;
      var first = visible[0], last = visible[visible.length - 1];
      var active = document.activeElement;
      if (e.shiftKey && (active === first || !panel.contains(active))) {
        e.preventDefault();
        try { last.focus(); } catch (err) { /* noop */ }
      } else if (!e.shiftKey && (active === last || !panel.contains(active))) {
        e.preventDefault();
        try { first.focus(); } catch (err) { /* noop */ }
      }
    }
  });
  if (nav) nav.addEventListener('click', function(e) {
    var b = e.target && e.target.closest ? e.target.closest('.sp-nav-btn') : null;
    if (b) setSection(b.getAttribute('data-sp-sec'));
  });

  // restore the last-used section (applied at the next open)
  var saved = null;
  try { saved = localStorage.getItem(SAVE_KEY); } catch (err) { /* private */ }
  if (saved && SECS.indexOf(saved) >= 0) window._sidePanel.sec = saved;

  // ── 🔄 Sincronização — TWO views now (the user's ask): 📋 Fontes
  //    (GET /api/webui/sync/status answers the same HTML partial the
  //    Sincronização page renders; the .sync-btn/.sync-all-btn clicks
  //    ride initSyncButtons' own body-delegated listener wherever the
  //    table lands) + a 30s refresh while the view is on screen (the
  //    sync page's own cadence), and 🩺 Diagnóstico (the pre-flight
  //    system checks — GET /api/webui/preflight/panel, the same
  //    partial the Sync page carries; lazy-loaded on its first
  //    activation, re-runnable via the card's own .pf-rerun button).
  //    [v2.2.0.4] mistral F3 — the hint's row count EXCLUDES the
  //    .sync-row-note annotation rows (the b3_dividends seed note
  //    always renders one, so "21 fontes" read one too many forever).
  //    [v2.2.0.4] openai F7 — a FAILED load shows its own "Tentar
  //    novamente" button; nothing stays frozen for the session. ──
  function bootSyncSection() {
    var holder = document.getElementById('sp-sync-holder');
    if (!holder) return;
    var pfHolder = document.getElementById('sp-preflight-holder');
    var chipRow = document.getElementById('sp-sync-subsecs');

    function paintView(view) {
      holder.hidden = view !== 'fontes';
      if (pfHolder) pfHolder.hidden = view !== 'diag';
      if (chipRow) Array.prototype.forEach.call(
        chipRow.querySelectorAll('.sp-subsec'), function(ch) {
          ch.classList.toggle('is-active',
            ch.getAttribute('data-sync-view') === view);
        });
    }

    function loadSyncTable() {
      fetch('/api/webui/sync/status')
        .then(function(r) { return r.ok ? r.text() : Promise.reject(r.status); })
        .then(function(html) {
          holder.innerHTML = html;
          var rows = holder.querySelectorAll(
            '.sync-table tbody tr[data-source]:not(.sync-row-note)');
          var stale = holder.querySelectorAll('.badge-stale').length;
          var total = rows.length;
          var hint = document.getElementById('sp-sync-hint');
          if (hint) hint.textContent = stale
            ? (stale + ' de ' + total + ' desatualizadas')
            : (total + ' fontes atualizadas');
        })
        .catch(function() {
          holder.innerHTML = '<div class="error">Falha ao carregar as ' +
            'fontes.</div>' +
            '<button type="button" class="settings-btn sp-retry-btn" ' +
            'data-sp-retry="sync">Tentar novamente</button>';
        });
    }

    function loadPreflight() {
      if (!pfHolder || pfHolder._loaded) return;
      pfHolder._loading = true;
      pfHolder.innerHTML = '<div class="loading">Executando diagnóstico…</div>';
      fetch('/api/webui/preflight/panel')
        .then(function(r) { return r.ok ? r.text() : Promise.reject(r.status); })
        .then(function(html) {
          pfHolder._loading = false;
          pfHolder._loaded = true;
          pfHolder.innerHTML = html;
        })
        .catch(function() {
          pfHolder._loading = false;
          pfHolder.innerHTML = '<div class="error">Falha ao executar o ' +
            'diagnóstico.</div>' +
            '<button type="button" class="settings-btn sp-retry-btn" ' +
            'data-sp-retry="diag">Tentar novamente</button>';
        });
    }

    if (chipRow) chipRow.addEventListener('click', function(e) {
      var ch = e.target && e.target.closest
        ? e.target.closest('.sp-subsec') : null;
      if (!ch) return;
      var view = ch.getAttribute('data-sync-view') || 'fontes';
      paintView(view);
      if (view === 'diag') loadPreflight();
      else loadSyncTable();
    });
    holder.addEventListener('click', function(e) {
      var rb = e.target && e.target.closest
        ? e.target.closest('[data-sp-retry="sync"]') : null;
      if (rb) loadSyncTable();
    });
    if (pfHolder) pfHolder.addEventListener('click', function(e) {
      var rb = e.target && e.target.closest
        ? e.target.closest('[data-sp-retry="diag"]') : null;
      if (rb) { pfHolder._loaded = false; loadPreflight(); }
    });

    loadSyncTable();
    // [v2.2.0.6] openai (v2.2.0.4's 2nd) — the refresh interval gets an
    // EXPLICIT lifecycle: a re-boot (a destroyed/re-created panel shell)
    // clears the previous timer instead of leaking one per boot (the
    // callback was already visibility-gated — no double fetches — but
    // N boots meant N zombie intervals ticking forever). The holder's
    // own existence check retires the timer if its DOM goes away.
    if (bootSyncSection._timer) clearInterval(bootSyncSection._timer);
    bootSyncSection._timer = setInterval(function() {
      if (!document.body.contains(holder)) {
        clearInterval(bootSyncSection._timer);
        bootSyncSection._timer = null;
        return;
      }
      if (window._sidePanel.open && window._sidePanel.sec === 'sync'
          && !holder.hidden) {
        loadSyncTable();
      }
    }, 30000);
  }

  // ── 🛠️ Global — the settings form, one schema section at a time
  //    (the subsection chips) with the cross-section search, the dirty
  //    rows/chips and the same PUT the Configurações page ships. The
  //    control vocabulary is the SHARED one (_settingsControlHtml —
  //    one copy, two chrome modes). ──
  function bootGlobalSection() {
    var root = document.getElementById('sp-settings-root');
    var search = document.getElementById('sp-settings-search');
    var chipRow = document.getElementById('sp-settings-subsecs');
    var noMatch = document.getElementById('sp-settings-no-match');
    if (!root) return;
    var state = { sections: [], values: {}, serverValues: {}, dirty: {},
                  subsec: '' };
    var saveBtn = null, resetBtn = null, msgEl = null;

    function renderChips() {
      if (!chipRow) return;
      chipRow.innerHTML = state.sections.map(function(sec) {
        var id = _settingsSecId(sec.name);
        return '<button type="button" class="sp-subsec' +
               (state.subsec === id ? ' is-active' : '') +
               '" data-subsec="' + esc(id) + '">' + esc(sec.name) + '</button>';
      }).join('');
      chipRow.hidden = !state.sections.length;
      updateChipDirty();
    }

    function updateChipDirty() {
      if (!chipRow) return;
      Array.prototype.forEach.call(chipRow.querySelectorAll('.sp-subsec'), function(ch) {
        var id = ch.getAttribute('data-subsec');
        var has = false;
        state.sections.forEach(function(sec) {
          if (_settingsSecId(sec.name) !== id) return;
          (sec.settings || []).forEach(function(s) {
            if (state.dirty[s.key]) has = true;
          });
        });
        ch.classList.toggle('has-dirty', has);
      });
    }

    function renderForm() {
      var html = state.sections.map(function(sec) {
        var rows = (sec.settings || []).map(function(s) {
          return _settingsRowHtml(s, state.values, state.dirty);
        }).join('');
        return '<div class="settings-section" id="sp-' + _settingsSecId(sec.name) +
               '" data-sec="' + _settingsSecId(sec.name) + '">' +
               '<h3>' + esc(sec.name) + '</h3>' + rows + '</div>';
      }).join('');
      html += '<div class="settings-savebar">' +
                '<span class="settings-msg" id="sp-settings-msg"></span>' +
                '<button type="button" class="settings-btn" id="sp-settings-reset">Descartar</button>' +
                '<button type="button" class="settings-btn primary" id="sp-settings-save" disabled>Salvar</button>' +
              '</div>';
      root.innerHTML = html;
      saveBtn = document.getElementById('sp-settings-save');
      resetBtn = document.getElementById('sp-settings-reset');
      msgEl = document.getElementById('sp-settings-msg');
      wireForm();
      updateBar();
      updateChipDirty();
    }

    function render() {
      renderChips();
      renderForm();
      renderGridsReset();
      applyFilter(true);
    }

    // [v2.2.0.7] THE ♻️ RESTAURAR GRIDS ACTION (the user's ask: "make
    // an option on 🛠️ Global to ♻️ Restaurar padrão to all those KPI
    // widgets on all pages BUT the painel") — one button under the
    // form; it clears page.grids (the Painel's own painel.layout is a
    // DIFFERENT key and stays), every grid re-flows to its defaults.
    function renderGridsReset() {
      var old = document.getElementById('sp-grids-reset-row');
      if (old) old.remove();
      var row = document.createElement('div');
      row.id = 'sp-grids-reset-row';
      row.className = 'settings-section sp-grids-reset-sec';
      row.setAttribute('data-sec', 'settings-sec-interface');
      row.innerHTML =
        '<div class="setting-row" data-search="grids kpis restaurar padrão páginas">' +
        '<div class="setting-label"><label>♻️ Grids de KPIs (todas as páginas)</label>' +
        '<div class="setting-help">Restaura o padrão dos grids de KPIs ' +
        'de TODAS as páginas (não afeta o Painel) — posições, tamanhos ' +
        'e cards ocultos voltam ao layout inicial.</div></div>' +
        '<div class="setting-ctl"><button type="button" class="settings-btn" ' +
        'id="sp-grids-reset-btn">♻️ Restaurar padrão</button></div></div>';
      root.appendChild(row);
      row.querySelector('#sp-grids-reset-btn').addEventListener(
        'click', function() {
          if (!window.confirm('Restaurar o layout padrão dos grids de ' +
              'KPIs de TODAS as páginas (o Painel não é afetado)?'))
            return;
          // [v2.2.0.8] U9 — the reset is AUTHORITATIVE: cancel the
          // debounced save first, or an in-flight 400ms timer could
          // write the OLD layouts back after this PUT landed.
          // [v2.2.0.9] G4 — the PUT now rides PageGrids' SERIALIZED
          // save chain (resetLayouts): it bumps the save generation
          // (every queued save dies at the fence), cancels any live
          // gesture, and lands strictly AFTER any in-flight save —
          // an older save can never complete after the reset. The
          // fetch/loadSettings/refreshManager this handler used to
          // own are resetLayouts' now.
          if (typeof PageGrids !== 'undefined' &&
              PageGrids.resetLayouts) {
            PageGrids.resetLayouts(
              function() {
                if (msgEl) msgEl.textContent = '✅ Grids restaurados';
              },
              function() {
                if (msgEl) msgEl.textContent = '⚠️ Falha ao restaurar';
              });
          }
        });
    }

    // one section at a time (the chip filter); a search term overrides
    // it — every section's matching rows show (SD.Next's search
    // reveals all), the sections' visibility itself decided here (the
    // section ids are schema-driven, so CSS attribute pairs can't
    // compare them — the JS owns the chip view + the search view).
    function applyFilter(force) {
      var q = search && search.value ? search.value.trim().toLowerCase() : '';
      if (!force && q === applyFilter._last &&
          root.getAttribute('data-subsec') === state.subsec) return;
      applyFilter._last = q;
      root.setAttribute('data-subsec', state.subsec);
      root.setAttribute('data-searching', q ? '1' : '');
      var any = false;
      Array.prototype.forEach.call(root.querySelectorAll('.settings-section'), function(sec) {
        var secOn = !q && state.subsec && sec.getAttribute('data-sec') !== state.subsec;
        var vis = 0;
        Array.prototype.forEach.call(sec.querySelectorAll('.setting-row'), function(row) {
          var on = !q || (row.getAttribute('data-search') || '').indexOf(q) >= 0;
          row.style.display = on ? '' : 'none';
          if (on) vis++;
        });
        sec.style.display = (vis && !secOn) ? '' : 'none';
        if (vis && !secOn) any = true;
      });
      if (noMatch) noMatch.hidden = any;
    }

    function wireForm() {
      function onEdit() {
        var key = this.getAttribute('data-key');
        if (!key) return;
        state.values[key] = this.type === 'checkbox' ? this.checked : this.value;
        state.dirty[key] = true;
        var row = this.closest ? this.closest('.setting-row') : null;
        if (row) row.classList.add('is-dirty');
        updateChipDirty();
        updateBar();
      }
      // ONLY the form controls carry data-key (the v2.0.10 lesson —
      // the row wrappers' data-key must never land in this selector).
      root.querySelectorAll('input[data-key], select[data-key], textarea[data-key]').forEach(function(el) {
        el.addEventListener('input', onEdit);
        el.addEventListener('change', onEdit);
      });
      root.querySelectorAll('.rules-editor').forEach(function(ed) {
        _wireRulesEditor(ed, state, root, render);
      });
      if (saveBtn) saveBtn.addEventListener('click', savePatch);
      if (resetBtn) resetBtn.addEventListener('click', function() {
        state.values = Object.assign({}, state.serverValues);
        state.dirty = {};
        render();
      });
    }

    function updateBar() {
      if (saveBtn) saveBtn.disabled = Object.keys(state.dirty).length === 0;
      if (msgEl) {
        msgEl.className = 'settings-msg';
        var n = Object.keys(state.dirty).length;
        msgEl.textContent = n > 0
          ? n + ' alteração' + (n > 1 ? 'ões' : '') + ' sem salvar' : '';
      }
    }

    function savePatch() {
      if (!saveBtn || saveBtn.disabled) return;
      var patch = {};
      Object.keys(state.dirty).forEach(function(k) { patch[k] = state.values[k]; });
      saveBtn.disabled = true;
      saveBtn.textContent = 'Salvando…';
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
            saveBtn.textContent = 'Salvar';
            saveBtn.disabled = false;
            if (msgEl) { msgEl.className = 'settings-msg is-error'; msgEl.textContent = errs; }
            return;
          }
          // [v2.2.0.4] mistral F5 — edits made WHILE the save was in
          // flight SURVIVE (the Configurações page's own v2.0.11
          // block, ported): the wholesale `values = res.values;
          // dirty = {}` cleared the flag of a second control edited
          // during the request, so the next save silently skipped it.
          var newer = {};
          Object.keys(state.dirty).forEach(function(k) {
            if (state.values[k] !== patch[k]) newer[k] = state.values[k];
          });
          Object.keys(patch).forEach(function(k) {
            if (state.values[k] === patch[k]) delete state.dirty[k];
          });
          state.values = Object.assign({}, res.j.values, newer);
          state.serverValues = Object.assign({}, res.j.values);
          // [v2.2.0.4] openai F6 — the shared revision: every surface
          // that saves bumps it and announces; the OTHER surface
          // refetches on its next activation (preserving unsaved
          // edits) instead of holding a stale snapshot that could
          // overwrite the newer server state.
          window.__settingsRev = (window.__settingsRev || 0) + 1;
          bootGlobalSection._rev = window.__settingsRev;
          document.dispatchEvent(new CustomEvent('webui:settings-saved'));
          render();
          // [v2.2.0.4] mistral F2 — the panel's save APPLIES the shell
          // keys too (ui.theme/ui.locale/ui.accent set a cookie the
          // shell only reads at render time — the page's own v2.0.9
          // block, ported): without the reload "✅ Salvo" lied and the
          // theme changed only on a manual F5.
          var applied = res.j.applied || [];
          if (applied.indexOf('ui.theme') >= 0 ||
              applied.indexOf('ui.locale') >= 0 ||
              applied.indexOf('ui.accent') >= 0) {
            saveBtn.textContent = 'Aplicando…';
            location.reload();
            return;
          }
          if (msgEl) { msgEl.className = 'settings-msg is-ok'; msgEl.textContent = '✅ Salvo'; }
          setTimeout(function() { if (msgEl) msgEl.textContent = ''; }, 2500);
        })
        .catch(function() {
          saveBtn.textContent = 'Salvar';
          saveBtn.disabled = false;
          if (msgEl) { msgEl.className = 'settings-msg is-error'; msgEl.textContent = 'Falha de rede'; }
        });
    }

    if (search) search.addEventListener('input', function() {
      clearTimeout(bootGlobalSection._t);
      bootGlobalSection._t = setTimeout(function() { applyFilter(); }, 250);
    });
    if (chipRow) chipRow.addEventListener('click', function(e) {
      var ch = e.target && e.target.closest ? e.target.closest('.sp-subsec') : null;
      if (!ch) return;
      state.subsec = ch.getAttribute('data-subsec');
      if (search) search.value = '';
      renderChips();
      applyFilter(true);
    });

    // [v2.2.0.4] openai F6/F7 — the LOADER is one reusable operation:
    // a FAILED boot paints its own retry (nothing stays frozen for the
    // session — the v2.2.0.3 error was a dead end), and a STALE boot
    // (another surface saved: the settings page, the panel before a
    // re-render) refetches on demand, PRESERVING unsaved edits (the
    // dirty keys keep their on-screen values; everything else takes
    // the server's newer truth).
    function loadSettings(preserveDirty) {
      var dirtyKeep = preserveDirty ? state.dirty : {};
      var dirtyVals = {};
      Object.keys(dirtyKeep).forEach(function(k) {
        dirtyVals[k] = state.values[k];
      });
      root.innerHTML = '<div class="loading">Carregando configurações…</div>';
      fetch('/api/webui/settings')
        .then(function(r) { return r.json(); })
        .then(function(j) {
          if (j && j._error) {
            root.innerHTML = '<div class="error">' + esc(j._error) + '</div>';
            return;
          }
          state.sections = (j && j.sections) || [];
          state.values = Object.assign({}, (j && j.values) || {}, dirtyVals);
          state.serverValues = Object.assign({}, (j && j.values) || {});
          state.dirty = dirtyKeep;
          if (!state.subsec && state.sections.length) {
            state.subsec = _settingsSecId(state.sections[0].name);
          }
          bootGlobalSection._rev = window.__settingsRev || 0;
          render();
        })
        .catch(function() {
          root.innerHTML = '<div class="error">Falha ao carregar as ' +
            'configurações.</div>' +
            '<button type="button" class="settings-btn sp-retry-btn" ' +
            'data-sp-retry="global">Tentar novamente</button>';
          var rb = root.querySelector('[data-sp-retry="global"]');
          if (rb) rb.addEventListener('click', function() { loadSettings(false); });
        });
    }
    loadSettings(false);
    bootGlobalSection._refresh = function() { loadSettings(true); };
    // the OTHER surface saved while this one is booted: refetch now
    // (the own-save path already synced _rev — this only fires on a
    // genuine foreign save, e.g. the Configurações page behind the
    // open panel).
    document.addEventListener('webui:settings-saved', function() {
      if (bootGlobalSection._rev !== (window.__settingsRev || 0)) {
        loadSettings(true);
      }
    });
  }

  // ── [v2.2.1.8] 🌐 ALERTAS DE MERCADO — the rules' own panel section
  //    (the user's ask: the editor left 🛠️ Global's Painel subsection
  //    for its own main tab on the ⚙️ sidebar). One dedicated surface:
  //    the SAME rules-editor vocabulary (_settingsControlHtml's
  //    type 'rules' + _wireRulesEditor) but with IMMEDIATE saves — a
  //    rules manager has no dirty bar; every add/remove PUTs
  //    painel.market_alerts right away, bumps the shared revision (🛠️
  //    Global refetches if open) and the Painel's next grid build
  //    reads the new rules. ──
  function bootMarketSection() {
    var root = document.getElementById('sp-market-body');
    var msgEl = document.getElementById('sp-market-msg');
    if (!root) return;
    var KEY = 'painel.market_alerts';
    var spec = { key: KEY, type: 'rules',
                 label: 'Alertas de mercado (regras)',
                 help: 'Ex.: IPCA 12m acima de 5; Meta Selic mudou; ' +
                       'BOVA11 caiu mais de 3. Valor em % para subiu/caiu ' +
                       '(3 = 3%).' };
    var state = { values: {}, dirty: {} };
    // [v2.2.1.8] review — the last-known-good array: a FAILED save
    // rolls the editor back (the optimistic chip would otherwise
    // vanish on the next reload — the server never received it).
    var lastGood = [];
    // [v2.2.1.9] openai 1 — THE SAVE CHAIN: every immediate save rides
    // ONE serialized promise queue. Overlapping PUTs used to race (A
    // and B in flight; A's late response confirmed the CURRENT state —
    // A+B — though only A was submitted, and B's failure rolled back
    // to a state the server never saw). The chain lands the puts in
    // order; each response judges ONLY the snapshot it submitted.
    var saveChain = Promise.resolve();
    // [v2.2.1.10] openai 4 — THE SAVE GENERATION: a FAILED save's
    // rollback repaint used to land while a QUEUED later save (B,
    // submitted from the editor's newer state) was still in flight —
    // B then landed on the server but the editor showed A's rollback
    // (a stale paint over a newer submitted state). Every submission
    // bumps the generation; a failure only repaints when it is the
    // NEWEST one (no queued successor owns the screen). lastGood
    // still advances on every success — the server-confirmed truth.
    var saveGen = 0;

    function flash(txt, ok) {
      if (!msgEl) return;
      // ok wears the .is-ok green; errors keep the base danger-red
      msgEl.className = 'cart-modal-msg' + (ok ? ' is-ok' : '');
      msgEl.textContent = txt;
      setTimeout(function() {
        if (msgEl.textContent === txt) msgEl.textContent = '';
      }, 2500);
    }

    function clearDirty() {
      var row = root.querySelector('.setting-row');
      if (row) row.classList.remove('is-dirty');
    }

    function saveRules() {
      // the SUBMITTED snapshot — the response judges THIS array, not
      // whatever state.values carries by the time the server answers
      // (a mid-flight edit used to advance lastGood to a state the
      // server never received).
      var submitted = (state.values[KEY] || []).slice();
      // [v2.2.1.10] openai 4 — this submission's own generation:
      // the rollback repaint below only runs while no NEWER
      // submission exists (a queued B still owns the screen).
      var gen = ++saveGen;
      saveChain = saveChain.then(function() {
        return fetch('/api/webui/settings', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ 'painel.market_alerts': submitted })
        })
          .then(function(r) {
            // [v2.2.1.9] openai 4 — response.ok IS the gate: an HTTP
            // error carrying a JSON body without ok===false used to
            // read as a success (a 500 with {} confirmed the save).
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.json();
          })
          .then(function(j) {
            if (!j || j.ok === false) throw new Error('rejected');
            lastGood = submitted.slice();
            // the immediate save landed — no dirty marker survives it
            clearDirty();
            // the shared revision — 🛠️ Global and the Configurações
            // page refetch on their next activation (their stale-checks
            // read this; the rules row is hidden there, but the
            // revision keeps every surface honest)
            window.__settingsRev = (window.__settingsRev || 0) + 1;
            document.dispatchEvent(
              new CustomEvent('webui:settings-saved'));
            flash('✅ Salvo', true);
          })
          .catch(function() {
            // roll back to the last-known-good rules + repaint — the
            // rollback restores the last SERVER-confirmed state, never
            // a mid-flight mix. [v2.2.1.10] openai 4 — ONLY when no
            // NEWER submission exists: a queued later save (B) still
            // owns the screen and its own response lands the server's
            // truth; repainting A's rollback now would clobber the
            // editor while B is in flight (server B ≠ screen A-old).
            if (gen === saveGen) {
              state.values[KEY] = lastGood.slice();
              render();
            }
            flash('⚠️ Falha ao salvar', false);
          });
      });
      // a chain failure never poisons the queue for the NEXT edit
      saveChain = saveChain.catch(function() {});
    }

    function render() {
      root.innerHTML =
        '<p class="cart-muted">💡 Condições de MERCADO (séries SGS + ' +
        'cotações) que acendem o cartão 🌐 Alertas de mercado no Painel — ' +
        'uma família separada dos ⚠️ Alertas de preço (que leem os seus ' +
        'limites por ticker). Cada regra salva imediatamente.</p>' +
        '<div class="settings-section">' +
        _settingsRowHtml(spec, state.values, null) +
        '</div>';
      var ed = root.querySelector('.rules-editor[data-rules-key="' + KEY + '"]');
      if (ed) _wireRulesEditor(ed, state, root, function() {
        // the wire's own rerender + the immediate save — a rules
        // manager never carries a dirty bar
        render();
        saveRules();
      });
    }

    root.innerHTML = '<div class="loading">Carregando regras…</div>';
    fetch('/api/webui/settings')
      .then(function(r) { return r.json(); })
      .then(function(j) {
        if (!j || j._error) {
          root.innerHTML = '<div class="error">' +
            esc((j && j._error) || 'Erro') + '</div>';
          return;
        }
        state.values[KEY] = (j.values || {})[KEY] || [];
        lastGood = (state.values[KEY] || []).slice();
        render();
      })
      .catch(function() {
        root.innerHTML = '<div class="error">Falha ao carregar as regras.' +
          '</div><button type="button" class="settings-btn sp-retry-btn" ' +
          'data-sp-retry="market">Tentar novamente</button>';
        var rb = root.querySelector('[data-sp-retry="market"]');
        if (rb) rb.addEventListener('click', function() {
          root.innerHTML = '<div class="loading">Carregando regras…</div>';
          bootMarketSection();
        });
      });
  }

  // ── 🔧 Gerenciar Painel — initHomeManage renders the same body here
  //    (the dual-body support); the chips filter the families. The boot
  //    itself is initHomeManage's — this just makes sure it ran. ──
  function bootManageSection() {
    if (typeof initHomeManage === 'function') initHomeManage(true);
  }
}

// ── System log feed — the side panel's 📜 section [v1.20 → v2.2.0.3] ─────
// The terminal tail made visible in-app (was its own right drawer; now
// the fourth section of the [v2.2.0.3] side panel). While the LOG
// SECTION is on screen (panel open + active) the feed is the SSE stream
// (GET /api/webui/logs/stream: one "snapshot" event with the whole ring
// buffer, then ~1s "logs" batches). Any other state degrades to a
// lightweight 15s poll of /api/webui/logs?after=<id> — enough to keep
// the unseen-ERROR badge counting on the ⚙️ button without holding a
// stream per page. openai's rule holds: closing the panel never cancels
// the feed — the poll keeps the badge honest (sync jobs run server-side,
// nothing user-visible dies with the drawer).
var SYSLOG_MAX_DOM = 500;
var _syslogFeed = null;   // {activate, deactivate} — initSidePanel calls

function initSyslogDrawer() {
  var sec = document.getElementById('sp-sec-log');
  if (!sec || sec._booted) return;
  sec._booted = true;

  var list = document.getElementById('syslog-list');
  var badge = document.getElementById('syslog-badge');
  var stateDot = document.getElementById('syslog-state');
  var pauseBtn = document.getElementById('syslog-pause');
  var clearBtn = document.getElementById('syslog-clear');
  var countEl = document.getElementById('syslog-count');
  var jumpBtn = document.getElementById('syslog-jump');
  var filters = document.getElementById('syslog-filters');

  var es = null;            // EventSource — only while the log is on screen
  var pollTimer = null;     // setInterval handle — only while it is not
  var entries = [];         // {id, ts, level, source, message}
  var lastId = 0;           // newest id ingested (poll anchor + SSE dedupe)
  var domId = 0;            // newest id rendered in the DOM
  var paused = false;
  var pinned = true;        // auto-scroll while the user is at the bottom
  var unseenErrors = 0;

  function isLiveView() {
    return !!(window._sidePanel && window._sidePanel.open &&
              window._sidePanel.sec === 'log');
  }

  function setLive(on) {
    if (stateDot) stateDot.className = 'syslog-state' + (on ? ' is-live' : '');
  }

  function updateBadge() {
    if (isLiveView()) unseenErrors = 0;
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
      if (e.level === 'error' && !isLiveView()) unseenErrors++;
      lastId = e.id;
    }
    if (entries.length > SYSLOG_MAX_DOM * 4) entries = entries.slice(-SYSLOG_MAX_DOM * 2);
    updateBadge();
    if (isLiveView()) {
      if (!paused) appendDom();
      updateCount();
    }
  }

  // ── feed: SSE while the log section is on screen, poll otherwise ──
  function connect() {
    if (es) return;
    if (typeof EventSource === 'undefined') {
      // [v2.2.0.4] openai F10 — no EventSource in this environment:
      // the POLL is the live transport (the v2.2.0.3 code just
      // returned, leaving the log frozen while active).
      startPolling();
      return;
    }
    try {
      es = new EventSource('/api/webui/logs/stream');
    } catch (err) {
      // a constructor failure (a blocked stream, an old engine):
      // same fallback — keep the 15s poll alive.
      es = null;
      startPolling();
      return;
    }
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

  // ── activation: the panel calls these when the log section comes on
  // screen / leaves it. The open/close, scrim, ESC and the page-scroll
  // lock are the PANEL's own now (initSidePanel) — the feed only owns
  // its transport. ──
  function activate() {
    unseenErrors = 0;
    pinned = true;
    if (jumpBtn) jumpBtn.hidden = true;
    updateBadge();
    stopPolling();
    connect();
    // The snapshot handler force-renders + scrolls; if SSE is unavailable
    // (very old browser) the already-polled entries still render:
    forceRender();
  }

  function deactivate() {
    disconnect();
    startPolling();
  }

  _syslogFeed = { activate: activate, deactivate: deactivate };

  // [v2.2.0.12] THE UNSEEN-ERROR DOOR (the user's report: "im seen on
  // top right on emote to ⚙️ Configurações a red number 1, but when i
  // click on ⚙️ it doesnt show from where, so i have no idea where the
  // notification comes from") — the badge counts ERROR-level log
  // entries ingested while the 📜 Log section was NOT on screen, but
  // the ⚙️ opened the panel on the LAST-SAVED section, so the red
  // number's source stayed invisible. TWO doors now: the count is
  // exposed to the panel (the ⚙️ opens straight on 📜 when the badge
  // is lit) and the badge ITSELF is clickable (straight to the log,
  // wherever the panel would otherwise land).
  window.__syslogUnseenErrors = function() { return unseenErrors; };
  if (badge) {
    badge.addEventListener('click', function(ev) {
      ev.stopPropagation();
      if (typeof window.__spOpen === 'function') window.__spOpen('log');
    });
  }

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

  // Start on the poll (badge-only, 15s, anchored on the first response) —
  // the panel activates the SSE when the user opens the log section.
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

// [v2.2.0.3] THE SHARED SETTINGS-CONTROL VOCABULARY — extracted from
// initSettingsPage so the side panel's 🛠️ Global section renders the
// exact same controls (openai's "one setting, one rendering — not two
// copies"): every type the SCHEMA emits (bool toggle · number+unit ·
// select · the 🌐 rules editor · the grid layout textarea · text).
function _settingsControlHtml(s, values) {
  var v = values[s.key];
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

// [v2.2.0.3] THE SHARED RULES-EDITOR WIRING — one copy for the page
// AND the side panel's Global section (the state + a rerender callback:
// the page re-renders its whole form, the panel its subsection view).
function _wireRulesEditor(ed, state, root, rerender) {
  var key = ed.getAttribute('data-rules-key');
  function setRules(arr) {
    state.values[key] = arr;
    state.dirty[key] = true;
    rerender();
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
}

// the row wrapper — the dirty flag rides the row element + the search
// haystack rides data-search (label + help + key — what a user greps).
function _settingsRowHtml(s, values, dirtyMap) {
  return '<div class="setting-row' + (dirtyMap && dirtyMap[s.key] ? ' is-dirty' : '') +
         '" data-key="' + esc(s.key) + '" data-search="' +
         esc((s.label + ' ' + (s.help || '') + ' ' + s.key).toLowerCase()) + '">' +
           '<div class="setting-label">' +
             '<span class="setting-name">' + esc(s.label) + '</span>' +
             (s.help ? '<span class="setting-help">' + esc(s.help) + '</span>' : '') +
           '</div>' +
           '<div class="setting-control">' + _settingsControlHtml(s, values) + '</div>' +
         '</div>';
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
    return _settingsControlHtml(s, state.values);
  }

  // row: the dirty flag rides the row element + the search haystack rides
  // data-search (label + help + key — the fields a user would grep for).
  // [v2.2.0.3] the builder is module-level (_settingsRowHtml) — the side
  // panel's 🛠️ Global section renders the SAME vocabulary (one copy of
  // the controls, two chrome modes — openai's "not two copies" rule).
  function rowHtml(s) {
    return _settingsRowHtml(s, state.values, state.dirty);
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
    // [v2.1.13 → v2.2.0.3] THE RULES EDITOR's own events — the shared
    // module wiring (_wireRulesEditor, extracted for the side panel's
    // 🛠️ Global section): the add button reads the three sub-controls,
    // the ✕ chips remove by index; both write the WHOLE rules array to
    // the setting's state + mark it dirty (a re-render refreshes the
    // chips). The sub-controls carry NO data-key — the generic
    // listeners never see them.
    root.querySelectorAll('.rules-editor').forEach(function(ed) {
      _wireRulesEditor(ed, state, root, render);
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
        // [v2.2.0.4] openai F6 — the shared revision (the panel's 🛠️
        // Global section refetches on its next activation instead of
        // holding this page's pre-save snapshot).
        window.__settingsRev = (window.__settingsRev || 0) + 1;
        document.dispatchEvent(new CustomEvent('webui:settings-saved'));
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

  // [v2.2.0.4] openai F6 — the page's own LOADER is reusable too: a
  // save on the PANEL (🛠️ Global) while this page stays mounted
  // announces itself; the page refetches the server's newer truth,
  // PRESERVING unsaved edits (the same dirty-keeping contract the
  // panel carries).
  function loadSettings(preserveDirty) {
    var dirtyKeep = preserveDirty ? state.dirty : {};
    var dirtyVals = {};
    Object.keys(dirtyKeep).forEach(function(k) {
      dirtyVals[k] = state.values[k];
    });
    fetch('/api/webui/settings')
      .then(function(r) { return r.json(); })
      .then(function(d) {
        state.sections = (d && d.sections) || [];
        state.values = Object.assign({}, (d && d.values) || {}, dirtyVals);
        state.serverValues = Object.assign({}, (d && d.values) || {});
        state.dirty = dirtyKeep;
        render();
      })
      .catch(function() {
        root.innerHTML = '<div class="error">Falha ao carregar as configurações.</div>';
      });
  }
  loadSettings(false);
  document.addEventListener('webui:settings-saved', function() {
    loadSettings(true);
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
// ── [v2.2.0] The company page's LIVE quote (the roadmap item) ────────────
// The LIVE chain serves the Carteira (posições, cards de conta, KPIs,
// 🟢, the 📅 Diário walk) — but the company page's own header quote
// read the synced cotahist close (the identity card's last_close).
// The header now polls the SAME /price read the ➕ Transação form
// uses (the live overlay first, the synced close as the fallback)
// every 60s while the page is open: when the quote row says `live`,
// the metric reads "Agora" with the 🟢 dot; otherwise it stays the
// honest "Último Fechamento" (the synced close, unchanged text).
var _companyLiveTimer = null;
// [v2.2.0.1] openai F3 — THE STALE-STATE RACE: the old afterSwap hook
// closed over the FIRST page's `apply` (and its ticker), so a
// company→company swap without a full reload armed the NEW ticker's
// timer while the one-time listener still fetched and painted the OLD
// ticker's price into the visible card; the timer also never stopped
// after leaving the company page. The hook now reads the CURRENT state
// (the latest arm's ticker + apply), and each apply self-retires when
// the page is no longer its own ticker's.
var _companyLiveState = { ticker: '', gen: 0, req: 0, active: false,
                          apply: null };
function armCompanyLiveQuote(ticker) {
  if (_companyLiveTimer) {
    clearInterval(_companyLiveTimer);
    _companyLiveTimer = null;
  }
  var state = _companyLiveState;
  state.ticker = ticker;
  state.gen++;
  state.req++;
  state.active = true;
  var myGen = state.gen;
  var apply = function() {
    var tc = document.getElementById('tab-content');
    var nowTk = tc ? (tc.getAttribute('data-ticker') || '') : '';
    // SELF-RETIRE: the page moved on (another company, another family)
    // or a newer arm replaced us — never paint.
    // [v2.2.0.2] openai F4 — TIMER OWNERSHIP: an OBSOLETE apply (the
    // old page's afterSwap callback running after the new arm landed)
    // must NOT touch the interval — the timer it sees belongs to the
    // NEW ticker now. Only the CURRENT generation's own apply may
    // retire the shared timer (a gen-mismatched clear used to kill
    // the new company's 60s poll the moment its fragment arrived).
    // [v2.2.0.3] openai F7 — THE CURRENT generation's apply retires
    // its own interval when it sees the company page has GONE AWAY
    // (left the company area with no new arm): the v2.2.0.2 "never
    // clear" left a 60s no-op interval armed for the rest of the
    // session. An obsolete gen still never touches the timer; only
    // the live generation may clear it.
    if (!state.active || myGen !== state.gen) {
      return;                            // obsolete — never paint, never clear
    }
    if (nowTk !== ticker) {
      // still the live generation, but the page moved on — retire
      // OUR OWN interval and deactivate (the afterSwap hook stops
      // re-applying too; the next company page re-arms fresh).
      if (_companyLiveTimer) {
        clearInterval(_companyLiveTimer);
        _companyLiveTimer = null;
      }
      state.active = false;
      return;
    }
    var card = document.querySelector('.identity-card');
    if (!card) return;                 // subtab without the header yet
    var valEl = card.querySelector('.value.price');
    if (!valEl) return;
    var metric = valEl.closest('.metric');
    var labelEl = metric ? metric.querySelector('.label') : null;
    if (!valEl.getAttribute('data-sync-close')) {
      valEl.setAttribute('data-sync-close', valEl.textContent.trim());
    }
    var today = new Date().toLocaleDateString('sv-SE');  // YYYY-MM-DD
    var myReq = ++state.req;          // only the LATEST request paints
    fetch('/api/webui/portfolio/price?ticker=' + encodeURIComponent(ticker) +
          '&date=' + today + '&_t=' + Date.now())
      .then(function(r) { return r.json(); })
      .then(function(j) {
        if (myReq !== state.req || myGen !== state.gen) return;
        // [v2.2.0.2] openai F5 — a FAILED JSON ANSWER (ok:false) is a
        // failed poll too: restore the synced close, never leave a
        // possibly-stale "Agora 🟢" on screen (the old branch just
        // returned and kept the last live read forever).
        if (!j || !j.ok) {
          valEl.textContent =
            valEl.getAttribute('data-sync-close') || valEl.textContent;
          if (labelEl) labelEl.textContent = 'Último Fechamento';
          return;
        }
        if (j.live && j.price != null) {
          valEl.textContent = 'R$ ' +
            String(j.price.toFixed(2)).replace('.', ',');
          if (labelEl) labelEl.textContent = 'Agora 🟢';
        } else {
          valEl.textContent =
            valEl.getAttribute('data-sync-close') || valEl.textContent;
          if (labelEl) labelEl.textContent = 'Último Fechamento';
        }
      })
      .catch(function() {
        // openai F3 — a FAILED poll restores the honest synced close
        // (the old catch kept a possibly-stale "Agora 🟢" alive for
        // the rest of the session).
        if (myReq !== state.req || myGen !== state.gen) return;
        valEl.textContent =
          valEl.getAttribute('data-sync-close') || valEl.textContent;
        if (labelEl) labelEl.textContent = 'Último Fechamento';
      });
  };
  state.apply = apply;
  apply();
  _companyLiveTimer = setInterval(apply, 60000);
  // the identity card arrives via the ASYNC htmx tab swap — the boot
  // apply() can race it (no card yet → silent no-op). One afterSwap
  // listener re-applies whenever the tab content lands (and on every
  // tab switch — the card is the persistent header every tab renders).
  // [v2.2.0.1] F3 — the hook reads the CURRENT state's apply (the
  // latest arm's own ticker), never a closure from the first page.
  // [v2.2.0.2] F4 — the hook re-applies ONLY when the swapped content
  // still belongs to the CURRENT armed ticker (a company A → B
  // navigation's first swap can still arrive late and fire the OLD
  // callback; the gen/ticker checks inside apply now make that a
  // no-op instead of a timer kill).
  if (typeof htmx !== 'undefined' && !armCompanyLiveQuote._swapHook) {
    armCompanyLiveQuote._swapHook = true;
    document.body.addEventListener('htmx:afterSwap', function() {
      if (_companyLiveTimer && _companyLiveState.active &&
          _companyLiveState.apply) {
        setTimeout(_companyLiveState.apply, 60);
      }
    });
  }
}

function initCompanyPage() {
  var tc = document.getElementById('tab-content');
  if (!tc || tc._booted) return;
  var ticker = tc.getAttribute('data-ticker');
  if (!ticker) return;
  tc._booted = true;
  // [v2.2.0] the header quote polls the live overlay (60s) — see
  // armCompanyLiveQuote above.
  armCompanyLiveQuote(ticker);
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

// ── [v1.7.1 fix2] The Anual/Trimestral pills — ONE delegated listener.
// [v2.2.1.5] THE SPLIT — this listener now serves the Visão Geral pane's
// own waterfall pills only (the pane's own _finPeriod copy drives the
// DRE waterfall); the Trajetória subtab's master switch wires its own
// per-pane listener in renderFinTrajetoria (the body walk below no-ops
// there — the pill is not inside #tab-fin-visao-geral).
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
  if (data.kpis && data.kpis.length) html += PageGrids.kpis(panel.id, data.kpis);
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
  if (data.kpis && data.kpis.length) html += PageGrids.kpis(panel.id, data.kpis);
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
  if (data.kpis && data.kpis.length) html += PageGrids.kpis(panel.id, data.kpis);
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
  if (data.kpis && data.kpis.length) html += PageGrids.kpis(panel.id, data.kpis);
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
  if (data.kpis && data.kpis.length) html += PageGrids.kpis(panel.id, data.kpis);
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

