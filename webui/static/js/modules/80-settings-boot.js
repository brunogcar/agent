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
      if (WATCH_WIDGET.ovData) {
        // [v2.2.1.3] THE SURFACE-AWARE REPAINT — the Painel and the
        // Carteira's own ⭐ read both stash into WATCH_WIDGET.ovData;
        // whichever surface RENDERED last owns the repaint (its
        // reRender callback), so the fundamentals land on the table
        // the user is actually looking at.
        (WATCH_WIDGET.reRender || renderPortfolioWidget)(WATCH_WIDGET.ovData);
      }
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
// [v2.2.1.3] THE SHARED ⭐ SURFACE — the watch table the Painel owns
// now also lives on the Carteira page (the user's ask: "add 🔎
// Tickers Observados below the grid"). The box HTML + the wiring are
// ONE surface-agnostic pair; renderPortfolioWidget and the carteira's
// renderCartWatch both consume them — the only per-surface difference
// is the Gerenciar button (the Painel's deep link vs the Carteira's
// own ⚙️ Observados & Cadastro section) and the rerender callback
// (which surface a sort/drag repaints).
function resolveWatchCols(d) {
  // [v2.0.18] The resolved COLUMN order (home.watch_columns — the
  // ⚙️ Gerenciar ⭐ section owns it); the payload's own catalog
  // wins when the server speaks, the client map is the fallback.
  var cols = d.watch_columns
    ? d.watch_columns.filter(function(c) { return WATCH_COLUMNS[c]; })
    : Object.keys(WATCH_COLUMNS);
  if (!cols.length) cols = Object.keys(WATCH_COLUMNS);
  return cols;
}

// [v2.2.1.3] The ⭐ box HTML — surface-agnostic. `manageBtnHtml` is
// the Gerenciar button the calling surface owns (the Painel's
// data-hm-open="watch" deep link vs the Carteira's own assets
// section). Everything else — the title, the pregão stamp, the
// quotes note, the honest degraded-fundamentals note, the sorted
// rows — is the SAME read both surfaces show.
function watchTableBoxHtml(d, cols, manageBtnHtml) {
  // [v1.28.3] the ⭐ Máx/Mín 52 sem columns join the table ("add
  // more info like max and min 52 weeks").
  // [v2.0.18] The table renders from the home.watch_columns order —
  // "add after the column Preço, Fechamento Anterior (display Fech.
  // Anterior) and Abertura" + "also make ⚙️ Gerenciar ⭐ management
  // of only this box, to add, remove and organize the columns".
  // Every min/max stays PLAIN (the main-price-only rule — only the
  // Preço wears the band pill).
  var wIcon = (window._pnlIcons && window._pnlIcons.watch) || '🔎';
  var html = '<div class="cart-widget"><div class="cart-widget-head"><h2>' + wIcon + ' Tickers Observados' +
    (d.session_date ? ' <span class="cart-widget-sub">· pregão ' + esc(d.session_date) + '</span>' : '') +
    '</h2>' + manageBtnHtml + '</div>';
  if (d.quotes_note) html += '<div class="home-note">' + esc(d.quotes_note) + '</div>';
  // [v2.0.20] The honest degraded note when the lazy fundamentals
  // map FAILED (openai 5 — a failed load is not an empty map): the
  // retry rides the next render (the ⚙️ save or a refresh).
  if (WATCH_WIDGET.fundError) {
    html += '<div class="home-note">⚠️ Fundamentos indisponíveis ' +
      'agora — as colunas de fundamentos tentam de novo na ' +
      'próxima atualização.</div>';
  }
  // [v2.0.20] EVERY column is CLICK-SORTABLE (the user's ask —
  // "make all the columns sortable") and the header is DRAGGABLE to
  // reorder (the user's ask — "make columns able to grab and drag
  // columns to organize columns as well"): click = sort (numeric via
  // the raw values — the PT-BR string sort was the transações bug's
  // exact class), drag = the column order (home.watch_columns — the
  // same list the ⚙️ box owns, one immediate save).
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
  return html;
}

// [v2.2.1.3] The ⭐ box WIRING — surface-agnostic. `rerender` is the
// calling surface's own repaint (a sort toggle or a column drop
// repaints the surface the table lives on, never the other one).
// The Alvo cell prompt, the header click-sort and the header column
// drag-and-drop are the same contract on both surfaces.
function wireWatchTable(box, d, rerender) {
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
        // [v2.2.1.3] the surface's own reload — the Painel refetches
        // its box; the Carteira reloads its own ⭐ read.
        (WATCH_WIDGET.reload || loadPortfolioWidget)(true);
      }).catch(function() {
        alert('Erro ao salvar o alvo — tente de novo.');
      });
    });
  });
  // [v2.0.20] The ⭐ header wiring — CLICK sorts (numeric by the
  // raw values; the arrow rides the th), DRAG reorders the columns
  // (live during the dragover, one immediate save on the drop — the
  // same home.watch_columns list the ⚙️ box owns).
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
        rerender(WATCH_WIDGET.ovData);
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
              // [v2.2.1.4] the Carteira's own 🧱 cache invalidates on
              // every PAINEL-side save (deepseek #4) — the next open
              // refetches instead of serving the stale order.
              if (j && j.ok && typeof window.__cartWatchColsInvalidate === 'function') {
                window.__cartWatchColsInvalidate();
              }
            })
            .catch(function() {
              painelOrderMsg('⚠️ Erro de rede ao salvar a ordem');
            });
          rerender(WATCH_WIDGET.ovData);
        }
      });
    });
  }
}

function renderPortfolioWidget(d) {
  var box = document.getElementById('home-portfolio');
  if (!box) return;
  WATCH_WIDGET.ovData = d;
  // [v2.2.1.3] the surface's own repaint + reload (ensureWatchFundamentals
  // re-renders WHICHEVER surface asked for the lazy map — the Painel
  // or the Carteira's own ⭐ read; the 🎯 Alvo save reloads the same).
  WATCH_WIDGET.reRender = renderPortfolioWidget;
  WATCH_WIDGET.reload = loadPortfolioWidget;
  {
      var cols = resolveWatchCols(d);
      var html = '';

      // ⭐ Tickers observados — own box, FIRST.
      // [v1.28.3] "Gerenciar" opens the ⚙️ box IN the Painel
      // (data-hm-open="watch") — the old link detoured through
      // /webui/carteira ("clicking from painel Gerenciar goes to
      // …/carteira / it should open a management box to do it in
      // painel, not in carteira").
      if (d.tickers && d.tickers.length) {
        html += watchTableBoxHtml(d, cols,
          '<button type="button" class="cart-widget-link hm-open-btn" ' +
          'data-hm-open="watch">⚙️ Gerenciar ⭐</button>');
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
      // [v2.2.1.3] THE SHARED WIRING — the ⭐ table's Alvo prompts, the
      // header click-sort and the column drag-and-drop live in ONE
      // surface-agnostic function now (the Carteira's own ⭐ read
      // consumes the same pair; the rerender callback repaints THIS
      // surface).
      wireWatchTable(box, d, renderPortfolioWidget);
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

// ── [v2.2.1.3] 🔎 Tickers Observados NA CARTEIRA — the user's ask:
//   "add the Tickers Observados widget from the Painel below the grid
//   on the Carteira page" (the /webui/carteira users wall and the
//   /webui/carteira/usuario/{id} accounts grid). The SAME ⭐ table the
//   Painel renders — the same columns (home.watch_columns), the same
//   sort state, the same 🎯 Alvo prompts, the same drag-to-reorder
//   header — through the same surface-agnostic builder/wiring pair.
//   The account-level page (/carteira/conta/{id}) keeps its own
//   book-only read: the watchlist is a Painel-level concern, not an
//   account-level one (the widget is simply absent there — the ⚙️
//   Colunas manager below still manages the shared columns from any
//   carteira page). ──
var _cartWatchGen = 0;
function loadCartWatch() {
  var box = document.getElementById('cart-watch-box');
  if (!box) return;
  var gen = ++_cartWatchGen;
  box.innerHTML = '<span class="loading">⏳ Carregando observados…</span>';
  fetch('/api/webui/portfolio/overview?_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(d) {
      if (gen !== _cartWatchGen) return;   // a level switch won the race
      if (!d || d._error || !d.tickers || !d.tickers.length) {
        // the honest empty — a watchlist with nothing watched reads
        // as nothing (the Painel's own contract), never an error box.
        box.innerHTML = '';
        return;
      }
      renderCartWatch(d);
    })
    .catch(function() {
      if (gen !== _cartWatchGen) return;
      box.innerHTML = '';
    });
}

function renderCartWatch(d) {
  var box = document.getElementById('cart-watch-box');
  if (!box) return;
  WATCH_WIDGET.ovData = d;
  // the surface's own repaint + reload (ensureWatchFundamentals and
  // the 🎯 Alvo save re-render/reload THIS surface when the carteira
  // rendered last — never the Painel's box the user cannot see).
  WATCH_WIDGET.reRender = renderCartWatch;
  WATCH_WIDGET.reload = loadCartWatch;
  var cols = resolveWatchCols(d);
  box.innerHTML = watchTableBoxHtml(d, cols,
    '<button type="button" class="cart-widget-link" data-cw-manage="1" ' +
    'title="Abrir o ⚙️ Gerenciar ⭐ da Carteira (observados e colunas)">⚙️ Gerenciar ⭐</button>');
  wireWatchTable(box, d, renderCartWatch);
  var mBtn = box.querySelector('[data-cw-manage]');
  if (mBtn) mBtn.addEventListener('click', function() {
    // the Carteira's OWN manager (the Painel's data-hm-open="watch"
    // deep link opens a dashboard-scoped section that does not exist
    // here) — the assets section + the 🧱 Colunas subtab.
    if (typeof window.__spOpen === 'function') window.__spOpen('assets');
    if (typeof window.__cartAssetsOpenSub === 'function') {
      window.__cartAssetsOpenSub('cols');
    }
  });
  // the ⭐ fundamentals lazy fetch — the same contract the Painel
  // rides (the map lands async and repaints through the surface's
  // own reRender above).
  ensureWatchFundamentals(cols.some(function(c) {
    return WATCH_COLUMNS[c] && WATCH_COLUMNS[c].fund;
  }));
}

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

function initHomeManage(fromPanel) {
  // [v2.2.0.3] THE DUAL-BODY BOOT (the side panel's 🔧 Gerenciar Painel
  // section): the manager renders into EVERY [data-hm-body] — the
  // Painel's own modal (home-manage-body) AND the panel's compact
  // body (sp-manage-body), on ANY page now. The boot needs at least
  // one of them; the click/drag/keydown wiring is DELEGATED at the
  // document level so a Painel page that arrives LATER (the HTMX
  // no-reload navigation) gets live buttons without a re-boot.
  // ``fromPanel``: the PANEL's own lazy activation — the only path that
  // pre-renders the panel body (the modal keeps its open()-lazy load;
  // a plain page boot must NOT spend the three loadState requests on
  // a panel nobody opened).
  // [v2.2.0.4] openai F1 — ONE manager, ONE state, ONE set of
  // delegated listeners: the v2.2.0.3 guard (`_booted && !fromPanel`)
  // let the panel's first activation RE-RUN the entire init — a second
  // `st` captured by a second set of document-level listeners, two
  // live managers that could double-PUT and disagree about the
  // layout. The panel's lazy body load is now its own IDEMPOTENT
  // step exposed by the booted manager (`_panelRender`, at the tail).
  var btn = document.getElementById('home-manage-btn');
  // [v2.2.0.7] the modal is retired — the manager renders into the
  // side panel's #sp-manage-body (base.html, every page); the boot
  // needs the panel body (the button alone no longer implies one).
  var panelBody = document.getElementById('sp-manage-body');
  if (!panelBody) return;
  if (initHomeManage._booted) {
    if (fromPanel && initHomeManage._panelRender) initHomeManage._panelRender();
    return;
  }
  initHomeManage._booted = true;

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
  // [v2.1.15.5] stars/starCatalog — the ⭐ Carteiras family's own
  // slice (the layout's star: ids + the account catalog).
  var st = { layout: [], kpiKeys: [], kpis: [], cards: [], alerts: [],
             stars: [], starCatalog: [],
             catalog: [], kpiCatalog: [], alertCatalog: [],
             // [v2.2.1.12] the 💼 Carteira manager family's catalog
             cartCatalog: [],
             watch: [], watchCols: [], loaded: false, loadError: false,
             icons: {}, _lastSaved: [] };

  function msg(text) {
    // [v2.2.0.3] BOTH surfaces carry the message line — the modal's
    // and the panel section's own (the mutations are shared state).
    var el = document.getElementById('home-manage-msg');
    if (el) el.textContent = text || '';
    var pel = document.getElementById('home-manage-msg-panel');
    if (pel) pel.textContent = text || '';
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
    // [v2.1.15.5] the ⭐ accounts' own slice (a stale star id for a
    // deleted account prunes at the render's own catalog filter).
    st.stars = cut('star:');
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
       // [v2.1.15.5] the ⭐ account card — the ranking's own band.
       (id.indexOf('star:') === 0 ? 4.5 :
       (id.indexOf('alert:') === 0
         ? (ALERT_H[id.slice(6)] || 2) : 3)));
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
      // [v2.1.15.5] the ⭐ Carteiras family — one id per starred account.
      'star': st.stars.map(function(a) { return 'star:' + a; }),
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
    // [v2.1.15.7] openai #5 — the STARS counter joins the family: a
    // star: entry hit PASS 1 with next['star'] undefined, fell through,
    // and PASS 2 appended it AFTER the other families — a settings
    // mutation silently moved the ⭐ cards to the end of the grid.
    var next = { macro: 0, ticker: 0, ranking: 0, alert: 0, star: 0 };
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
    // [v2.1.15.5] star joins the paste families.
    var families = { macro: true, ticker: true, ranking: true,
                     alert: true, star: true };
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
    // [v2.2.1.16] openai 6 — the shared cleanPainelLayout() owns the
    // normalization (one door for every layout PUT in the file; the
    // composite's client-only flags retired with the monster).
    var _cleanLayout = cleanPainelLayout(st.layout);
    fetch('/api/webui/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        'painel.layout': _cleanLayout,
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
    var bodies = document.querySelectorAll('[data-hm-body]');
    if (!bodies.length) return;
    // [v2.1.1] NO DERIVATION HERE — the v2.1.0 bug: render() re-derived
    // the lists from st.layout on EVERY render, reverting the ▲▼🗑️+
    // mutations before the save read them (deriveLists runs once per
    // load now — see loadState). render() only paints.
    // A failed settings load must NOT render empty lists — the next
    // mutation would save them and wipe the user's layout.
    if (st.loadError) {
      var errHtml = '<p class="cart-muted">⚠️ Não foi possível carregar ' +
        'as configurações — feche e abra de novo.</p>';
      Array.prototype.forEach.call(bodies, function(b) {
        b.innerHTML = errHtml;
      });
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
    // [v2.2.1.15] U7 — the hidden KPIs ride ORGANIZED BY CATEGORY
    // (Juros · Inflação · Câmbio · Índices · Cripto · Commodities —
    // the same families the Macro/Mercado pages speak), never the
    // one long undifferentiated strip.
    var hiddenKpis = st.kpiCatalog
      .map(function(c) { return c.key; })
      .filter(function(k) { return st.kpiKeys.indexOf(k) < 0; });
    h += '<section class="cart-manage-sec" data-hm-sec="macro"><h4>' + iconFor('macro') + ' KPIs macro</h4>' +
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
      // [v2.2.1.15] U7 — the hidden KPIs BY CATEGORY: the keys ride
      // the catalog's own order (first-appearance), every category a
      // labeled row of its own (+ buttons unchanged — data-hm-showm).
      // [v2.2.2.0] U3 ("organize 🧩 Outros into the other existing
      // categories") — the category now rides the PAYLOAD row itself
      // (the backend's own _KPI_CATEGORY map — ONE source of truth, the
      // same catalog that feeds the ⚙️ box); the inline map below is
      // the FALLBACK for older payloads only. The 'Outros' bucket is
      // GONE: every catalog key carries a real family (Juros ·
      // Inflação · Câmbio · Índices · Cripto · Commodities), and a
      // future key whose category is somehow missing renders its ➕
      // buttons WITHOUT a bucket label — never a catch-all "Outros"
      // row again.
      var KPI_CATEGORY = {
        selic_aa: 'Juros', selic_mercado_mes: 'Juros',
        selic_mercado_12m: 'Juros', cdi_aa: 'Juros',
        cdi_mercado_mes: 'Juros', cdi_mercado_12m: 'Juros',
        meta_selic: 'Juros', meta_selic_mercado_mes: 'Juros',
        meta_selic_mercado_12m: 'Juros', tr: 'Juros',
        ipca_mes: 'Inflação', ipca_ano: 'Inflação', ipca_12m: 'Inflação',
        igpm_mes: 'Inflação', igpm_ano: 'Inflação', igpm_12m: 'Inflação',
        inpc_mes: 'Inflação', inpc_ano: 'Inflação', inpc_12m: 'Inflação',
        poupanca_mes: 'Inflação', poupanca_ano: 'Inflação',
        poupanca_12m: 'Inflação',
        usd_brl: 'Câmbio', eur_brl: 'Câmbio',
        eur_usd: 'Câmbio', cad_usd: 'Câmbio', gbp_usd: 'Câmbio',
        jpy_usd: 'Câmbio', cny_usd: 'Câmbio',
        ibov: 'Índices', sp500: 'Índices', nasdaq: 'Índices',
        ndx: 'Índices',
        btc: 'Cripto', eth: 'Cripto',
        ada: 'Cripto', sol: 'Cripto',
        gold: 'Commodities', silver: 'Commodities',
        brent: 'Commodities', dxy: 'Commodities',
        iron: 'Commodities', soy: 'Commodities', corn: 'Commodities',
        coffee: 'Commodities', pulp: 'Commodities'
      };
      // the payload's own category map (key → category), when present
      var rowCat = {};
      (st.kpiCatalog || []).forEach(function(c) {
        if (c && c.category) rowCat[c.key] = c.category;
      });
      var CAT_ICON = { 'Juros': '🏦', 'Inflação': '📈', 'Câmbio': '🌎',
                       'Índices': '📊', 'Cripto': '🪙',
                       'Commodities': '🛢️' };
      var catOrder = [];
      var catKeys = {};
      hiddenKpis.forEach(function(k) {
        var c = rowCat[k] || KPI_CATEGORY[k] || '';
        if (!catKeys[c]) { catKeys[c] = []; catOrder.push(c); }
        catKeys[c].push(k);
      });
      h += '<div class="hm-hidden-block">' +
        catOrder.map(function(c) {
          return '<div class="hm-hidden-row">' +
            (c ? '<span class="hm-hidden-title">' +
             (CAT_ICON[c] || '') + ' ' + esc(c) + ':</span>' : '') +
            catKeys[c].map(function(k) {
              return '<button class="cart-btn hm-enable" data-hm-showm="' +
                esc(k) + '" title="Mostrar no Painel">+ ' +
                esc(kpiTitle(k)) + '</button>';
            }).join('') + '</div>';
        }).join('') + '</div>';
    }
    h += '</section>';

    // 📊 KPIs de tickers
    h += '<section class="cart-manage-sec" data-hm-sec="kpis"><h4>' + iconFor('ticker') + ' KPIs de tickers</h4>' +
      '<p class="cart-muted">💡 Cards de cotação (tamanho médio, na própria ' +
      'faixa entre os KPIs macro e os rankings) — ações, FIIs, ETFs e ' +
      'BDRs (ex.: PETR4, HGBS11, BOVA11, AAPL34).</p>' +
      // [v2.2.0.4] openai F2 / mistral F1 — NO IDS inside the dual body:
      // the same html renders into EVERY [data-hm-body] (the modal's
      // AND the panel's), so an id exists TWICE on the Painel and
      // every getElementById read the MODAL's input (the panel's ➕
      // was dead on its own headline page). The add-row controls are
      // data-attribute addressed and every consumer scopes its lookup
      // to the event's OWN body now.
      '<div class="cart-watch-add">' +
      '<input type="text" class="hm-kpi-input" maxlength="8" placeholder="PETR4" ' +
      'style="text-transform: uppercase;" aria-label="Ticker do KPI">' +
      '<button class="cart-btn" data-hm-add="kpi">➕ Adicionar</button></div>';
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
    h += '<section class="cart-manage-sec" data-hm-sec="cards"><h4>' + iconFor('ranking') + ' Cards de ranking</h4>' +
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

    // [v2.1.15.5] ⭐ Carteiras — the grid's FIFTH family: one card per
    // starred account (the header reads the day gain; the rows are the
    // account's tickers with live quote $/% + the position). The
    // catalog rides the payload (star_catalog).
    // [v2.1.15.6] ONLY THE ⭐ (the user's rule: "i just want the
    // carteiras with ⭐, to make easier to select") — the catalog now
    // lists the accounts that carry the ⭐ (the carteira page's own
    // ☆→⭐ toggle on the account card), titled "usuário · carteira" so
    // same-named accounts across users tell apart.
    if (st.starCatalog.length) {
      var starTitle = function(k) {
        for (var i2 = 0; i2 < st.starCatalog.length; i2++) {
          if (st.starCatalog[i2].key === k) return st.starCatalog[i2].title;
        }
        return k;
      };
      // a stale star id (a deleted account) prunes here — the ⚙️ list
      // never shows a phantom row.
      var knownStars = {};
      st.starCatalog.forEach(function(c) { knownStars[c.key] = true; });
      st.stars = st.stars.filter(function(k) { return knownStars[k]; });
      var hiddenStars = st.starCatalog
        .map(function(c) { return c.key; })
        .filter(function(k) { return st.stars.indexOf(k) < 0; });
      h += '<section class="cart-manage-sec" data-hm-sec="stars">' +
        '<h4>' + iconFor('star') + ' Carteiras</h4>' +
        '<p class="cart-muted">💡 Só as contas com ⭐ aparecem aqui — ' +
        'marque com ☆ → ⭐ no cartão da conta (página da Carteira). ' +
        'Cada conta ⭐ marcada abaixo ganha um card no Painel: o ' +
        'cabeçalho lê o ganho do dia e as linhas os tickers da conta ' +
        'com cotação ao vivo, posição e %.</p>';
      h += st.stars.length
        ? '<ul class="cart-manage-list" data-hm-list="stars">' +
          st.stars.map(function(k, i) {
            return '<li data-hm-key="' + esc(k) + '">' + dragHandle() +
              '<label class="hm-card-label">' +
              '<input type="checkbox" checked data-hm-star="' + esc(k) + '">' +
              '<span class="cart-mname">' + esc(starTitle(k)) + '</span></label>' +
              '<span class="cart-actions">' + sizeControls('star:' + k) +
              rowsSelect('star:' + k) +
              '<button class="cart-icon-btn" data-hm-del-s="' + i +
              '" title="🗑️ Remover o ⭐ do Painel">🗑️</button></span></li>';
          }).join('') + '</ul>'
        : '<p class="cart-muted">Nenhuma conta com card — marque as ⭐ abaixo.</p>';
      if (hiddenStars.length) {
        h += '<div class="hm-hidden-row"><span class="hm-hidden-title">' +
          'Com ⭐, sem card:</span>' + hiddenStars.map(function(k) {
            return '<button class="cart-btn hm-enable" data-hm-showstar="' +
              esc(k) + '" title="Mostrar no Painel">+ ' +
              esc(starTitle(k)) + '</button>';
          }).join('') + '</div>';
      }
      h += '</section>';
    }

    // [v2.1.0] ⚠️ Avisos — the grid's fourth family. The catalog rides
    // the home payload (alert_catalog).
    // [v2.1.8] STALE IDS NEVER SHOW (and never ride a re-save): a
    // retired alert widget can still live in a SAVED painel.layout —
    // the server drops it at resolve; the ⚙️ box prunes it here too
    // (no phantom rows, and the next save writes the clean list).
    // [v2.2.1.12] THE 💼 CARTEIRA SPLIT (the user's ask: "create new
    // subtab for ⭐Carteiras and change icon to 💼 Carteira — move
    // widgets 💰 Últimos proventos / 📅 Próximos proventos / 🧪 Simular
    // (what-if) / 🔥 Proventos ano × mês / 💼 Carteira (resumo)"): the
    // five carteira cards left THIS section for their own 💼 subtab
    // (the ids stay the ONE alert:<key> scheme — the flat layout list
    // st.alerts feeds both sections; each renders its family's slice).
    var _knownAlerts = {};
    st.alertCatalog.concat(st.cartCatalog).forEach(function(c) {
      _knownAlerts[c.key] = true;
    });
    st.alerts = st.alerts.filter(function(k) {
      return _knownAlerts[k];
    });
    // the per-family section builder — same list markup, same
    // handlers (the checkbox/delete/hidden rows ride the family's own
    // keys; the drag commits the PARTIAL reorder inside st.alerts).
    var _hmFamilySec = function(opts) {
      var fam = opts.fam, icon = opts.icon, label = opts.label,
          blurb = opts.blurb, listName = opts.listName;
      var cat = fam === 'ports' ? st.cartCatalog : st.alertCatalog;
      var familyKeys = cat.map(function(c) { return c.key; });
      var mine = st.alerts.filter(function(k) {
        return familyKeys.indexOf(k) >= 0;
      });
      var title = function(k) {
        for (var i = 0; i < cat.length; i++) {
          if (cat[i].key === k) return cat[i].title;
        }
        return k;
      };
      var hidden = familyKeys.filter(function(k) {
        return st.alerts.indexOf(k) < 0;
      });
      var hh = '<section class="cart-manage-sec" data-hm-sec="' + fam +
        '"><h4>' + icon + ' ' + label + '</h4>' +
        '<p class="cart-muted">' + blurb + '</p>';
      hh += mine.length
        ? '<ul class="cart-manage-list" data-hm-list="' + listName + '">' +
          mine.map(function(k) {
            return '<li data-hm-key="' + esc(k) + '">' + dragHandle() +
              '<label class="hm-card-label">' +
              '<input type="checkbox" checked data-hm-alert="' + esc(k) + '">' +
              '<span class="cart-mname">' + esc(title(k)) + '</span></label>' +
              '<span class="cart-actions">' + sizeControls('alert:' + k) +
              // [v2.2.1.13] openai 9 — the delete rides the KEY, never
              // the flat index (an index-carrying button deletes the
              // wrong card the moment the rendered list goes stale —
              // the value-keyed contract the checkbox/show handlers
              // already own).
              '<button class="cart-icon-btn" data-hm-del-a="' +
              esc(k) +
              '" title="🗑️ Ocultar aviso">🗑️</button></span></li>';
          }).join('') + '</ul>'
        : '<p class="cart-muted">Nenhum card visível nesta família.</p>';
      if (hidden.length) {
        hh += '<div class="hm-hidden-row"><span class="hm-hidden-title">Ocultos:</span>' +
          hidden.map(function(k) {
            return '<button class="cart-btn hm-enable" data-hm-showa="' + esc(k) +
              '" title="Mostrar no Painel">+ ' + esc(title(k)) + '</button>';
          }).join('') + '</div>';
      }
      return hh + '</section>';
    };
    // the 💼 CARTEIRA family (the user's own subtab — the five
    // carteira cards; each renders its account selector client-side)
    if (st.cartCatalog.length) {
      h += _hmFamilySec({
        fam: 'ports', icon: '💼', label: 'Carteira',
        listName: 'ports',
        blurb: '💡 Os cards de CARTEIRA do Painel — 💰 Últimos e 📅 ' +
          'Próximos proventos, o 🧪 Simular (what-if), a 🔥 heatmap ' +
          'ano × mês e o 💼 resumo (patrimônio · resultado dia / mês / ' +
          'ano / total · caixa). Arraste no grid para onde fizer ' +
          'sentido. [v2.2.1.15] A seção mora dentro da aba ⭐ Carteiras ' +
          '(a subaba própria 💼 foi fundida nela — o mesmo gerenciar, ' +
          'uma porta só).'
      });
    }
    h += _hmFamilySec({
      fam: 'alerts', icon: iconFor('alert'), label: 'Avisos',
      listName: 'alerts',
      blurb: '💡 Os avisos do Painel — ⚠️ Alertas de preço (cada alerta ' +
        'do book com a cotação ao vivo), 📊 Indicadores macro (o widget ' +
        'curado do usuário: TR · Meta Selic · Selic mercado 12m e as ' +
        'famílias IPCA/IGP-M/INPC — mês · 12m · ano, três leituras por ' +
        'linha), 📅 Caixa — próximos 30 dias, 🌐 Alertas de mercado ' +
        '(as regras de limite), 🏢 Registro de cluster (insiders), ⚠️ ' +
        'Proventos que pararam, ⚠️ Corte de dividendo (o pagador que ' +
        'pagou ≥30% abaixo da média dos 4 anteriores) e 📡 Radar de ' +
        'resultados (a demonstração nova do book, receita e margem vs ' +
        'o ano anterior). Leitura local (sem sincronizar pela rede). ' +
        'Arraste no grid para onde fizer sentido.'
    });

    // ⭐ Tickers Observados — the watchlist, IN the Painel
    // [v2.0.18] …and its COLUMN MANAGER (the user's ask: "also make
    // ⚙️ Gerenciar ⭐ management of only this box, to add, remove and
    // organize the columns") — which columns the table shows and in
    // what order (home.watch_columns; the same manage flow as the
    // three card sets: ☑ + ▲▼ + ⠿ drag, immediate save).
    h += '<section class="cart-manage-sec" data-hm-sec="watch"><h4>' + iconFor('watch') + ' Tickers Observados</h4>' +
      '<p class="cart-muted">💡 Os tickers acompanhados no Painel — com ' +
      'cotação, variação do dia e máx/mín de 52 semanas.</p>' +
      '<div class="cart-watch-add">' +
      '<input type="text" class="hm-watch-input" maxlength="8" placeholder="PETR4" ' +
      'style="text-transform: uppercase;" aria-label="Ticker observado">' +
      '<button class="cart-btn" data-hm-add="watch">➕ Adicionar</button></div>';
    h += st.watch.length
      ? '<ul class="cart-manage-list">' + st.watch.map(function(tk) {
          var tv = st.watchTargets[tk];
          var tnum = (tv && typeof tv === 'object')
            ? tv.price : (tv || null);
          return '<li><span class="cart-mname cart-tk">' + esc(tk) + '</span>' +
            '<input type="number" step="0.01" min="0" class="hm-target-input"' +
              ' data-hm-target="' + esc(tk) + '" value="' +
              (tnum != null ? esc(String(tnum)) : '') +
              '" placeholder="—"' +
              ' title="🎯 Preço-alvo de ' + esc(tk) + ' (vazio = sem alvo)"' +
              ' aria-label="Preço-alvo de ' + esc(tk) + '">' +
            '<span class="cart-actions">' +
            '<button class="cart-icon-btn" data-hm-del-w="' + esc(tk) +
            '" title="🗑️ Remover dos observados">🗑️</button></span></li>';
        }).join('') + '</ul>'
      : '<p class="cart-muted">💡 Nenhum ticker observado — adicione acima ' +
        'ou pela ⭐ na página da empresa.</p>';
    h += '<p class="cart-muted">🎯 O Preço-alvo de cada observado — a ' +
      'mesma coluna Alvo da tabela ⭐ (deixe vazio sem alvo).</p>';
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

    // [v2.2.0.2] 🕰️ O QUE MUDOU — the movers' ASSET-KIND filter (the
    // user's ask: "add a config to select what kind of asset to show,
    // if its BDR, regular B3 assets, UNITs, etc"). Empty = ALL kinds;
    // a saved non-empty list is the whitelist. The 📈 Os maiores do
    // dia group reads it server-side (painel.digest_types).
    var KINDS = [
      ['acao', 'Ações B3'], ['fii', 'FIIs'], ['etf', 'ETFs'],
      ['unit', 'UNITs'], ['bdr', 'BDRs']];
    var enabled = st.digestTypes.length
      ? st.digestTypes : KINDS.map(function(k) { return k[0]; });
    h += '<section class="cart-manage-sec" data-hm-sec="digest"><h4>' + iconFor('digest') + ' O que mudou — tipos de ativo</h4>' +
      '<p class="cart-muted">💡 Quais tipos de ativo podem aparecer nos ' +
      '📈 Os maiores do dia (desmarque todos para ver TUDO).</p>' +
      '<div class="hm-kinds-row">' +
      KINDS.map(function(k) {
        return '<label class="hm-card-label hm-kind-label">' +
          '<input type="checkbox" data-hm-kind="' + k[0] + '"' +
          (enabled.indexOf(k[0]) >= 0 ? ' checked' : '') + '>' +
          '<span class="cart-mname">' + esc(k[1]) + '</span></label>';
      }).join('') + '</div></section>';

    // [v2.2.0.3] every body wears the SAME html (the modal's full
    // view + the panel's chip-filtered view — one state, two chrome
    // modes) and the panel's subsection chips arm themselves.
    Array.prototype.forEach.call(bodies, function(b) {
      b.innerHTML = h;
    });
    buildPanelChips();
  }

  // [v2.2.0.3] the PANEL's subsection chips — the user's "selectable
  // subsections" ask: one family at a time on #sp-manage-body (the
  // data-subsec attribute drives the CSS filter); the modal keeps the
  // full scroll. The chips live OUTSIDE the re-rendered bodies, so the
  // pick survives every mutation render.
  var _panelSubsec = 'macro';
  // [v2.2.0.6] THE FAMILY TABS — the icon vocabulary + labels the
  // user listed (📈 KPIs macro · 📊 KPIs tickers · 🃏 Rankings ·
  // ⭐ Carteiras · ⚠️ Avisos · ⭐ Observados · 🕰️ Digest), rendered in
  // BOTH manager surfaces (the modal's #home-manage-subsecs AND the
  // panel's #sp-manage-subsecs — the same strip, one active family,
  // both [data-hm-body] elements filter off data-subsec). The ICONS
  // read st.icons (painel.icons + the defaults) — the ✏️ on each tab
  // edits the family's emoji and EVERY place that names the family
  // follows (both tab strips, the modal's section headers, the page's
  // own ⭐ Observados / 🕰️ digest headers — one edit, all places).
  // [v2.2.1.12] 💼 CARTEIRA joins the strip (the user's ask: "create
  // new subtab … and change icon to 💼 Carteira") — the five carteira
  // widgets' own family, right after ⭐ Carteiras.
  var _HM_FAMILIES = [
    ['macro', 'KPIs macro'], ['kpis', 'KPIs tickers'],
    ['cards', 'Rankings'], ['stars', 'Carteiras'],
    ['alerts', 'Avisos'],
    ['watch', 'Observados'],
    ['digest', 'Digest']];
  // [v2.2.1.15] U8 — THE 💼 SUBTAB MERGED INTO ⭐ CARTEIRAS (the
  // user's ask): the ports family is no longer its own chip — the
  // 💼 Carteira manage section rides INSIDE the ⭐ Carteiras tab (the
  // CSS shows both sections under data-subsec="stars"); the chip's
  // own row left with the split. The icon vocabulary keeps 'ports'
  // (the SECTION's header still reads its 💼).
  var _HM_ICON_DEFAULTS = { macro: '📈', ticker: '📊', ranking: '🃏',
                            star: '⭐', ports: '💼', alert: '⚠️',
                            watch: '🔎', digest: '🕰️' };

  function iconFor(sec) {
    return st.icons[sec] || _HM_ICON_DEFAULTS[sec] || '·';
  }

  function _paintTabs() {
    var fam = _panelSubsec;
    // [v2.2.1.15] U8 — a stale pick (a family chip that no longer
    // exists — the retired 'ports') falls back to the first family,
    // never a blank body.
    var _fams = _HM_FAMILIES.map(function(f) { return f[0]; });
    if (_fams.indexOf(fam) < 0) fam = _panelSubsec = _fams[0];
    var html = _HM_FAMILIES.map(function(f) {
      var ic = f[0] === 'kpis' ? iconFor('ticker')
             : (f[0] === 'cards' ? iconFor('ranking')
             : (f[0] === 'stars' ? iconFor('star')
             : (f[0] === 'alerts' ? iconFor('alert')
             : (f[0] === 'watch' ? iconFor('watch')
             : (f[0] === 'digest' ? iconFor('digest')
             : iconFor('macro'))))));
      return '<button type="button" class="sp-subsec' +
        (f[0] === fam ? ' is-active' : '') +
        '" data-hm-family="' + f[0] + '" title="' + esc(f[1]) +
        '">' + ic + '<span>' + esc(f[1]) + '</span></button>';
    }).join('');
    ['home-manage-subsecs', 'sp-manage-subsecs'].forEach(function(id) {
      var row = document.getElementById(id);
      if (row) row.innerHTML = html;
    });
    // both bodies carry the active family (the shared CSS filter)
    document.querySelectorAll('[data-hm-body]').forEach(function(b) {
      b.setAttribute('data-subsec', fam);
    });
  }

  function _bindTabs() {
    ['home-manage-subsecs', 'sp-manage-subsecs'].forEach(function(id) {
      var row = document.getElementById(id);
      if (!row || row._pgTabsBound) return;
      row._pgTabsBound = true;
      row.addEventListener('click', function(e) {
        var ch = e.target && e.target.closest
          ? e.target.closest('.sp-subsec') : null;
        if (!ch) return;
        _panelSubsec = ch.getAttribute('data-hm-family');
        _paintTabs();
      });
    });
    _paintTabs();
  }

  function buildPanelChips() { _bindTabs(); }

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
        // [v2.2.0.2] the FLAT values ride along (they carry the hidden
        // keys too — the moved editors' storage: the ⭐ targets, the
        // per-scope income-goal map).
        if (j && j.values && typeof j.values === 'object') {
          Object.keys(j.values).forEach(function(k) { vals[k] = j.values[k]; });
        }
        // [v2.2.0.6] THE SECTION ICONS — one editable vocabulary
        // (painel.icons over the defaults); the tabs, the section
        // headers AND the page's own family headers read it.
        st.icons = (vals['painel.icons']
                    && typeof vals['painel.icons'] === 'object')
          ? vals['painel.icons'] : {};
        window._pnlIcons = Object.assign(
          {}, { macro: '📈', ticker: '📊', ranking: '🃏', star: '⭐',
                alert: '⚠️', watch: '🔎', digest: '🕰️' }, st.icons);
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
        // [v2.2.0.2] THE ⭐ TARGETS (the user's move: "probably the
        // best place is painel - ⚙️ Gerenciar Painel") — the map the
        // ⭐ table's Alvo cell writes; the manage box edits it per
        // ticker here.
        st.watchTargets = (vals['portfolio.watch_targets']
                           && typeof vals['portfolio.watch_targets'] === 'object')
          ? vals['portfolio.watch_targets'] : {};
        // [v2.2.0.2] the 🕰️ movers' asset-kind filter (empty = all)
        st.digestTypes = Array.isArray(vals['painel.digest_types'])
          ? vals['painel.digest_types'].map(String)
          : [];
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
    var scat = (window._homeData && window._homeData.star_catalog) || null;
    var rlayout = (window._homeData && window._homeData.layout) || null;
    if (cat && cat.length) {
      st.catalog = cat;
      st.kpiCatalog = kcat && kcat.length ? kcat : [];
      st.alertCatalog = acat || [];
      st.cartCatalog = (window._homeData && window._homeData.cart_catalog) || [];
      st.starCatalog = scat || [];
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
          st.cartCatalog = d.cart_catalog || [];
          st.starCatalog = d.star_catalog || [];
          if (!st.layout.length && d.layout && d.layout.length) {
            st.layout = d.layout;
          }
          done();
        })
        .catch(function() {
          if (_hmTmr) clearTimeout(_hmTmr);
          st.catalog = []; st.kpiCatalog = [];
          st.alertCatalog = []; st.cartCatalog = [];
          st.starCatalog = []; st.layout = [];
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

  // ── one delegated listener for the whole body (re-rendered per
  // change). [v2.2.0.3] THE DELEGATION MOVED TO THE DOCUMENT: the
  // manager now lives in TWO bodies (the modal + the side panel's
  // sp-manage-body) and the Painel page can arrive LATER over HTMX —
  // a document-level listener with the [data-hm-body] containment
  // guard serves every body, present or future, once.
  function _inHmBody(e) {
    var el = e.target;
    return !!(el && el.closest && el.closest('[data-hm-body]'));
  }
  document.addEventListener('click', function(e) {
    if (!_inHmBody(e)) return;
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
    // [v2.2.0.4] openai F2 / mistral F1 — the add-row buttons are
    // data-hm-add addressed and the input lookup is scoped to the
    // CLICK's OWN [data-hm-body] (the dual-body fix: the v2.2.0.3 ids
    // existed twice on the Painel and getElementById always answered
    // the modal's — the panel's ➕ read an empty input and silently
    // saved nothing).
    var _addKind = t.getAttribute('data-hm-add');
    if (_addKind === 'kpi' || _addKind === 'watch') {
      var _addBody = t.closest('[data-hm-body]');
      if (!_addBody) return;
      if (_addKind === 'kpi') {
        var _ki = _addBody.querySelector('.hm-kpi-input');
        var err = addTicker(st.kpis, (_ki || {}).value);
        if (err) { msg(err); return; }
        touched = true;
      } else {
        var _wi = _addBody.querySelector('.hm-watch-input');
        var wv = ((_wi || {}).value || '').trim().toUpperCase();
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
      }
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
    } else if (t.hasAttribute('data-hm-del-s')) {
      // [v2.1.15.5] remove a ⭐ account card
      i = parseInt(t.getAttribute('data-hm-del-s'), 10);
      st.stars.splice(i, 1);
      touched = true;
    } else if (t.hasAttribute('data-hm-showstar')) {
      // [v2.1.15.5] star an account (at the end of the ⭐ slice)
      k = t.getAttribute('data-hm-showstar');
      if (st.stars.indexOf(k) < 0) { st.stars.push(k); touched = true; }
    } else if (t.hasAttribute('data-hm-del-a')) {
      // [v2.2.1.13] openai 9 — the VALUE-KEYED hide (the flat index
      // left with the flat-list layout the two families share): the
      // attribute carries the alert KEY; indexOf answers the live
      // position whatever the rendered order.
      k = t.getAttribute('data-hm-del-a');
      var _di = st.alerts.indexOf(k);
      if (_di >= 0) {
        st.alerts.splice(_di, 1);
        touched = true;
      }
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

  document.addEventListener('change', function(e) {
    if (!_inHmBody(e)) return;
    var cb = e.target;
    if (!cb || !cb.hasAttribute) return;
    // [v2.2.0.2] THE ⭐ TARGET INPUTS — the per-ticker preço-alvo
    // editor (the user's move from Configurações: "probably the best
    // place is painel - ⚙️ Gerenciar Painel"). One input per observed
    // ticker; the change merges into portfolio.watch_targets (the SAME
    // map the ⭐ table's Alvo cell writes — an existing DIRECTION is
    // preserved, only the price moves), PUTs, and refreshes the ⭐
    // table behind the modal.
    // [v2.2.0.2] the 🕰️ kinds checkboxes — one PUT of the whole list
    if (cb.hasAttribute('data-hm-kind')) {
      var kindsOn = [];
      // [v2.2.0.3] collect from the EVENT's own body — two bodies
      // render the same state, but the list must never carry both
      // copies' duplicates.
      var kindHost = cb.closest('[data-hm-body]');
      (kindHost || document).querySelectorAll('[data-hm-kind]').forEach(function(k) {
        if (k.checked) kindsOn.push(k.getAttribute('data-hm-kind'));
      });
      fetch('/api/webui/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 'painel.digest_types': kindsOn })
      }).then(function(r) { return r.json(); })
        .then(function(j) {
          if (j && j.errors && j.errors['painel.digest_types']) {
            msg('Erro: ' + j.errors['painel.digest_types']);
            return;
          }
          st.digestTypes = kindsOn;
          msg(kindsOn.length
            ? '✅ Maiores do dia: ' + kindsOn.join(', ')
            : '✅ Maiores do dia: todos os tipos.');
          loadHomeData();
        })
        .catch(function() { msg('Erro ao salvar os tipos.'); });
      return;
    }
    if (cb.hasAttribute('data-hm-target')) {
      var tTk = cb.getAttribute('data-hm-target');
      var tVal = String(cb.value || '').trim().replace(',', '.');
      var map = {};
      Object.keys(st.watchTargets || {}).forEach(function(k) {
        map[k] = st.watchTargets[k];
      });
      if (tVal === '' || !(isFinite(parseFloat(tVal)) &&
                           parseFloat(tVal) > 0)) {
        delete map[tTk];
      } else {
        var oldT = map[tTk];
        var dir = (oldT && typeof oldT === 'object' && oldT.dir)
          ? oldT.dir : null;
        map[tTk] = dir ? { price: parseFloat(tVal), dir: dir }
                       : parseFloat(tVal);
      }
      fetch('/api/webui/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 'portfolio.watch_targets': map })
      }).then(function(r) { return r.json(); })
        .then(function(j) {
          if (j && j.errors && j.errors['portfolio.watch_targets']) {
            msg('Erro: ' + j.errors['portfolio.watch_targets']);
            return;
          }
          st.watchTargets = map;
          msg('✅ Alvo de ' + tTk + ' salvo.');
          loadPortfolioWidget(true);
        })
        .catch(function() { msg('Erro ao salvar o alvo.'); });
      return;
    }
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
    // [v2.1.15.5] the ⭐ account checkboxes share the flow
    if (cb.hasAttribute('data-hm-star')) {
      var sk = cb.getAttribute('data-hm-star');
      if (!cb.checked) {
        var si2 = st.stars.indexOf(sk);
        if (si2 >= 0) st.stars.splice(si2, 1);
      } else if (st.stars.indexOf(sk) < 0) {
        st.stars.push(sk);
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
    // [v2.2.1.12] 'ports' rides the PARTIAL reorder (the 💼 and ⚠️
    // sections render ONE flat st.alerts in two family slices —
    // dragging inside a section reorders only that family's keys,
    // keeping every other key in its flat position).
    var partial = (which === 'alerts' || which === 'ports');
    var arr = which === 'macro' ? st.kpiKeys
      : which === 'kpis' ? st.kpis
      : (partial ? st.alerts
      : which === 'watchcols' ? st.watchCols
      : which === 'stars' ? st.stars
      : which === 'cards' ? st.cards : null);
    if (!arr) return;
    var order = [];
    Array.prototype.forEach.call(ul.querySelectorAll(':scope > li[data-hm-key]'),
      function(row) { order.push(row.getAttribute('data-hm-key')); });
    if (partial) {
      // the family's own slice (the catalog keys of THIS section)
      var _pcat = which === 'ports' ? st.cartCatalog : st.alertCatalog;
      var _pk = _pcat.map(function(c) { return c.key; });
      var _pidx = [];
      arr.forEach(function(k, ix) {
        if (_pk.indexOf(k) >= 0) _pidx.push(ix);
      });
      // only commit when the slice's order actually changed (keys
      // intact — the list re-renders on every mutation)
      if (order.length !== _pidx.length) return;
      if (order.every(function(k, ix) { return k === arr[_pidx[ix]]; })) return;
      // the STABLE PARTIAL reorder — each family slot takes the next
      // dragged key, the other keys keep their flat positions
      _pidx.forEach(function(ix, j) { arr[ix] = order[j]; });
    } else {
      // only commit when the order actually changed (keys intact —
      // the list is re-rendered on every other mutation, so a
      // half-state can't sneak in here)
      if (order.length !== arr.length ||
          arr.some(function(k, i) { return k !== order[i]; })) return;
      arr.length = 0;
      Array.prototype.push.apply(arr, order);
    }
    // [v2.1.1] a ⭐ COLUMN reorder is NOT a grid mutation — the layout
    // and its positions save untouched (putLayout); the grid families'
    // drags re-flow through the order (saveLayout).
    msg(''); render();
    if (which === 'watchcols') putLayout(); else saveLayout();
  }
  document.addEventListener('dragstart', function(e) {
    if (!_inHmBody(e)) return;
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
  document.addEventListener('dragover', function(e) {
    if (!hmDrag || !_inHmBody(e)) return;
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
  document.addEventListener('drop', function(e) {
    if (!hmDrag || !_inHmBody(e)) return;
    e.preventDefault();
    hmDragCommit();
  });
  document.addEventListener('dragend', function(e) {
    if (!_inHmBody(e)) return;
    hmDragCommit();
  });

  // Enter in the add inputs = the ➕ button
  // [v2.2.0.4] openai F2 — the lookup is scoped to the event's OWN
  // body: the v2.2.0.3 code getElementById'd the FIRST hm-*-add in
  // the document (the modal's), so Enter in the PANEL's input
  // clicked the MODAL's button — dead exactly on the Painel.
  document.addEventListener('keydown', function(e) {
    if (e.key !== 'Enter' || !_inHmBody(e)) return;
    var cls = e.target ? e.target.className : '';
    if (cls && cls.indexOf && cls.indexOf('hm-kpi-input') >= 0) {
      e.preventDefault();
      var b = e.target.closest('[data-hm-body]').querySelector('[data-hm-add="kpi"]');
      if (b) b.click();
    } else if (cls && cls.indexOf && cls.indexOf('hm-watch-input') >= 0) {
      e.preventDefault();
      var wb = e.target.closest('[data-hm-body]').querySelector('[data-hm-add="watch"]');
      if (wb) wb.click();
    }
  });

  // [v2.2.0.3] THE MODAL WIRING IS DELEGATED + CONDITIONAL AT CLICK
  // TIME (not boot time): the first boot may happen OFF the Painel
  // (the panel's own 🔧 section), and the Painel page then arrives
  // LATER over HTMX — a boot-time btn/dlg binding would leave the
  // freshly arrived modal dead. open() re-reads the modal at every
  // call; the 🗑 close/backdrop handlers re-arm on every open too.
  function open(sec) {
    // [v2.2.0.7] THE RIGHT SIDE PANEL IS THE MANAGER'S HOME (the
    // user's ask: every 🔧 opens the panel — no more modal boxes).
    // A deep link (the ⭐ table's Gerenciar button) switches the tab.
    if (sec) _panelSubsec = sec;
    if (typeof window.__spOpen === 'function') window.__spOpen('manage');
    loadState(function() { render(); });
  }

  // The Painel's own ⚙️ button + the widget's "⚙️ Gerenciar ⭐" button
  // (rendered async by loadPortfolioWidget) — BOTH delegated at the
  // document body, the same pattern as the syslog: alive for every
  // Painel arrival, present or future.
  document.body.addEventListener('click', function(e) {
    var b = e.target && e.target.closest
      ? e.target.closest('[data-hm-open], #home-manage-btn') : null;
    if (!b) return;
    open(b.getAttribute('data-hm-open') || undefined);
  });

  // [v2.2.0.4] openai F1/F7 — the PANEL body's own initial loadState+render,
  // exposed as an IDEMPOTENT operation on the ONE booted manager (the
  // v2.2.0.3 code re-ran the whole init for it — see the boot guard
  // above). The modal re-loads at every open; the panel loads once, at
  // its own section activation; its mutations save immediately either
  // way. A FAILED load clears the loaded flag so the next activation
  // retries (openai F7 — a transient network error used to freeze the
  // section "booted" for the whole browser session).
  initHomeManage._panelRender = function() {
    if (!panelBody || initHomeManage._panelLoaded) return;
    initHomeManage._panelLoaded = true;
    panelBody.innerHTML = '<span class="loading">Carregando configurações…</span>';
    loadState(function() {
      render();
      if (st.loadError) {
        // the retry: the error view carries its own button (the same
        // loader, fresh attempt — _panelLoaded re-arms first).
        initHomeManage._panelLoaded = false;
        panelBody.innerHTML =
          '<p class="cart-muted">⚠️ Não foi possível carregar as ' +
          'configurações.</p>' +
          '<button type="button" class="cart-btn" data-hm-retry-panel>' +
          'Tentar novamente</button>';
        panelBody.querySelector('[data-hm-retry-panel]').addEventListener(
          'click', function() { initHomeManage._panelRender(); });
      }
    });
  };
  if (panelBody && fromPanel) initHomeManage._panelRender();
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
    // [v2.2.1.12] openai 4 — THE ALERTS BRIDGE SWEEP: a settle that
    // landed a page with no #carteira-root clears the Carteira's
    // refresh hook (the connected guard is the belt; this is the
    // suspenders — the stale closure never lingers past the swap).
    if (typeof window.__cartRefreshState === 'function' &&
        !document.getElementById('carteira-root')) {
      window.__cartRefreshState = null;
    }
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
    // [v2.2.0.9] Ticker — the category panes' sections + the busca
    // (no-op elsewhere: only /webui/ticker* carries #ticker-root).
    initTickerPage();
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
    // [v2.2.0.3] the side panel (idempotent — the _sidePanelInitDone
    // guard no-ops on every HTMX settle after the first; the panel
    // itself lives in base.html, so it never re-renders).
    initSidePanel();
    // [v2.2.0.6] the per-page KPI grid system (the 🔧 Gerenciar Grid
    // button + the shared modal + the gestures) — idempotent per load.
    PageGrids.init();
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
  // [v2.2.1.6] the ☰ left drawer (the Menu button's six-page sidebar —
  // the shell's own markup, one boot per process).
  initLeftDrawer();
  // [v1.20] System log drawer (base.html — every page) + the
  // schema-driven settings form (settings.html — the loader no-ops
  // everywhere else).
  initSyslogDrawer();
  initSettingsPage();
  // [v2.2.0.3] THE SIDE PANEL (base.html — every page): the ⚙️
  // topbar door + the four sections (sync · global · manage · log).
  initSidePanel();
  // [v2.2.0.6] the per-page KPI grid system — the DIRECT full-page
  // load twin (the afterSettle block above covers the HTMX swaps; the
  // view registry resets on both paths).
  PageGrids.init();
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
  // [v2.2.0.9] Ticker — direct full-page load (the /webui/ticker*
  // pages are server-rendered; the boot guard no-ops on every other
  // page).
  initTickerPage();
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
