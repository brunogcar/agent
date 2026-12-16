// ═══ [v2.2.0.9] 🏷️ TICKER PAGE — the four category panes + the busca ══════
// The new Main tab's boot (template: webui/templates/pages/ticker.html —
// id-holed only, this block owns every byte of its DOM below the
// loader placeholder). Three pieces:
//
//   1. THE RANKING GRID — each category pane fetches
//      /api/webui/ticker/section/{family} (the Painel's four ranking
//      families × this page's four market categories) and renders the
//      cards through PageGrids.kpis as 📊 ticker-size RICH cards
//      (draggable/resizable/hideable like every grid card — the
//      v2.2.0.6 system, key "ticker:<family>").
//   2. THE LISTING — the complete per-category universe under the grid,
//      client-side paginated (50/page) with a ticker/nome substring
//      filter and click-to-sort headers (the RAW numerics ride each
//      payload row — the *_br formatted strings are display-only).
//   3. THE 🔍 BUSCA pane — /api/webui/ticker/filters fills the three
//      catalog dropdowns, the form submits to /api/webui/ticker/search
//      and the results table renders whatever columns the synced
//      instruments table carries (PRAGMA-driven, 10 to 52 wide).
//
// THE NO-LIVE CONTRACT (the user's explicit rule): every row is the
// last pregão's EOD close — no live dot, no live chain, the payload's
// own note says so (homeTickerRow's twin minus the dot).
//
// The family pills are plain <a href> server navigations (the deep-nav
// interceptor's own scope is .page-company/.page-mercado/.page-macro —
// the ticker page rides the htmx settle), so ONE boot loads only the
// ACTIVE family; every settle lands on a FRESH #ticker-root and this
// guard re-runs on it (the element-scoped _booted pattern).
function rankRowHtml(r) {
  // [v2.2.0.9] homeTickerRow's EOD twin: NO live dot (every row here
  // is the last pregão's close — the ring would only add noise ×10
  // rows ×4 cards), and the SAME signed-variation classes
  // (val-neg/val-pos/val-zero on the string's own sign char, the
  // home's own rule).
  // [v2.2.0.12] TWO reads join the row (the user's asks): the extra
  // slot AFTER THE NAME ("Maiores Altas — after name add Negócios" /
  // "Maiores Volumes — after name add Volumes (R$)" — the payload's
  // extra object, now carried by EVERY card: negócios for altas/
  // baixas/negócios, volume for the volumes card) and the PRICE PILL
  // on the main value ("apply price color scheme to Cotação" — the
  // payload now carries the shared {pill, text, range} object; the
  // pill rides the .tk-val exactly like the Painel's rows).
  var v = r.variation;
  var vHtml;
  if (v === null || v === undefined) {
    vHtml = '<span class="muted">—</span>';
  } else {
    var cls = v.charAt(0) === '-' ? 'val-neg'
            : (v.charAt(0) === '+' ? 'val-pos' : 'val-zero');
    vHtml = '<span class="' + cls + '">' + valEsc(v) + '</span>';
  }
  var name = r.name == null ? '' : String(r.name);
  // The extra's own read: negócios for the three trade-ranked cards,
  // volume for the money card — the label rides the tooltip, the
  // text rides its own muted column (homeTickerRow's info-slot twin,
  // as a real grid column so every card's rows align).
  var extraHtml = '<span class="tk-extra muted">—</span>';
  var extraTip = valEsc(name);
  if (r.extra && r.extra.text) {
    extraHtml = '<span class="tk-extra" title="' +
      valEsc(r.extra.label || '') + ' — ' + valEsc(r.extra.text) + '">' +
      valEsc(r.extra.text) + '</span>';
    extraTip = valEsc(r.extra.label || '') + ' — ' + valEsc(r.extra.text);
  }
  return '<a class="ticker-row" href="/webui/company/' +
    encodeURIComponent(r.ticker) + '" title="' + extraTip + '">' +
    '<span class="tk">' + tkPillHtml(r.ticker) + '</span>' +
    '<span class="tk-info" title="' + valEsc(name) + '">' +
      valEsc(name) + '</span>' +
    '<span class="tk-extra-col">' + extraHtml + '</span>' +
    '<span class="tk-val">' + homePricePill(r.price, r.value) + '</span>' +
    '<span class="tk-var">' + vHtml + '</span>' +
    '</a>';
}

function rankCardHtml(card) {
  // One 📊 ranking card's body — the .tk-rank-card shape (app.css
  // [v2.2.0.9]): head (title + the pregão subtitle) + the scrollable
  // rows. A degraded card names its own missing source (the Painel's
  // homeCard convention — the error rides the CARD, never the pane).
  var body;
  if (card.error) {
    body = '<div class="home-card-error">' + valEsc(card.error) + '</div>';
  } else {
    body = (card.rows || []).map(rankRowHtml).join('') ||
      '<p class="cart-muted">Sem dados neste pregão.</p>';
  }
  return '<div class="tk-rank-card">' +
    '<div class="tk-rank-head"><h4>' + valEsc(card.title) + '</h4>' +
    '<span class="tk-rank-sub">' + valEsc(card.subtitle || '') + '</span></div>' +
    '<div class="tk-rank-scroll">' + body + '</div>' +
    '</div>';
}

function initTickerPage() {
  var root = document.getElementById('ticker-root');
  // The element-scoped boot guard (initToolsPage's own pattern): the
  // no-reload tab navigation swaps #content wholesale, so the guard
  // rides the ELEMENT — a fresh ticker-root re-boots, every later
  // settle on the same root no-ops.
  if (!root || root._booted) return;
  root._booted = true;

  // [v2.2.0.11] openai P1-3 — THE FAMILY STATE SURVIVES NAVIGATION: the
  // no-reload tab swap destroys #ticker-root wholesale, and every
  // re-boot built a FRESH st (the user's page/filter/sort per family —
  // and the shared sort — all reset the moment they left the tab and
  // came back). The state object rides window now: a re-boot reuses
  // the same st (the per-family rows + pages + filters + the shared
  // sort), only the per-boot FLIGHT TOKENS reset (the panes are fresh
  // DOM — an old token would never match a new pane anyway). The
  // family itself re-reads the deep link the route shipped (the pill
  // the user clicked owns the family), falling back to the SURVIVING
  // family when the route carries none.
  var _survived = window.__tickerPageState || null;
  var st = { family: (root.getAttribute('data-family')
                      || (_survived ? _survived.family : 'acoes')),
             gens: {}, fam: (_survived ? _survived.fam : {}),
             loaded: (_survived ? _survived.loaded : {}),
             sortKey: (_survived ? _survived.sortKey : 'volume'),
             sortDir: (_survived ? _survived.sortDir : -1),
             listing: null, cards: null };
  window.__tickerPageState = st;
  var FAMILIES = ['acoes', 'bdr', 'etf', 'fii'];
  // [v2.2.0.10] THE LISTING'S PER-FAMILY STATE (the eager-load fix):
  // with the four panes loading in parallel, the page/filter/rows set
  // must live PER FAMILY — the old single st.listRows/ListPage meant
  // whichever family's flight landed LAST owned every table on the
  // page. sortKey/sortDir stay shared (one sort choice, every pane's
  // headers echo it — the v2.2.0.9 UX).
  function famState(family) {
    if (!st.fam[family]) {
      st.fam[family] = { page: 1, filter: '', rows: [] };
    }
    return st.fam[family];
  }
  // [v2.2.0.10] THE MULTI-SET LISTING (the user's ask: "make the list
  // on that table, multiple sets in different columns, i think the
  // page can fit at least 4"): on wide screens the listing renders as
  // N side-by-side column SETS (each set its own compact table — a
  // different slice of the page), so ~4× the rows read per screen;
  // under 900px the single full table stands (the sets grid hides).
  // [v2.2.0.11] each set became a NAMED bordered card (its own
  // position-range header: "Nº 1–25") carrying the Nome column.
  // [v2.2.0.12] THE FOUR-SET TAKE (the user's follow-up: "make 4 sets
  // of columns with tickers") — FOUR sets now (was five; the wider
  // set table with Negócios + Volumes (R$) after the name reads
  // better with one fewer band), PER_PAGE 4 × 25 = 100 rows, and the
  // SET TABLE carries the full column family: Ticker · Nome ·
  // Negócios · Volumes (R$) · Cotação · Var % (the user's ask: "add to
  // listagem completa, columns after name — Negócios and Volumes
  // (R$)").
  var SETS = 4;               // column sets on desktop
  var PER_PAGE = SETS * 25;   // rows per page (100 — shared with the mobile table)
  // The listing header's sort keys → the payload row's RAW field (the
  // *_br formatted strings are display-only; "9,99" must never sort
  // above "10,00").
  // [v2.2.0.12] trades joins the sortable set (the Negócios column's
  // own header).
  var SORT_FIELD = { ticker: 'ticker', name: 'name', close: 'close',
                     variation: 'variation_pct', volume: 'volume',
                     trades: 'trades' };
  // The busca table's display names (the instruments table's own
  // column ids are the headers' source of truth; the map only prettifies
  // the ones we know).
  var SEARCH_COLS = { TckrSymb: 'Ticker', CrpnNm: 'Nome/Empresa',
                      SctyCtgyNm: 'Categoria', SgmtNm: 'Segmento',
                      MktNm: 'Mercado', ISIN: 'ISIN' };
  // [v2.2.0.10] the columns whose CELLS render as colored v-pills (the
  // vocab palette rides the payload's colors map) + the right-aligned
  // ones (the ISIN header/cells — the user's ask).
  var SEARCH_PILL_COLS = { MktNm: 1, SctyCtgyNm: 1, SgmtNm: 1 };
  var SEARCH_NUM_COLS = { ISIN: 1 };   // right-aligned header + mono cells

  // ── the listing: filter → sort → the page slice (per FAMILY) ────
  function tkFilteredRows(family) {
    var fs = famState(family);
    var q = (fs.filter || '').trim().toLowerCase();
    if (!q) return fs.rows.slice();
    return fs.rows.filter(function(r) {
      return ((r.ticker || '').toLowerCase().indexOf(q) >= 0) ||
             ((r.name || '').toLowerCase().indexOf(q) >= 0);
    });
  }

  function tkSortedRows(rows) {
    var f = SORT_FIELD[st.sortKey] || 'volume';
    var numeric = st.sortKey !== 'ticker' && st.sortKey !== 'name';
    var dir = st.sortDir;
    return rows.slice().sort(function(a, b) {
      var ka = a[f], kb = b[f];
      if (ka === null || ka === undefined) {
        if (kb === null || kb === undefined) return 0;
        return 1;    // empties always last (the val-table's own rule)
      }
      if (kb === null || kb === undefined) return -1;
      if (numeric) return ((Number(ka) || 0) - (Number(kb) || 0)) * dir;
      return String(ka).localeCompare(String(kb), 'pt-BR') * dir;
    });
  }

  function tkArrow(key) {
    if (st.sortKey !== key) return '';
    return st.sortDir > 0 ? ' ▲' : ' ▼';
  }

  function tkVarHtml(v) {
    if (v === null || v === undefined) return '<span class="muted">—</span>';
    var cls = v.charAt(0) === '-' ? 'val-neg'
            : (v.charAt(0) === '+' ? 'val-pos' : 'val-zero');
    return '<span class="' + cls + '">' + valEsc(v) + '</span>';
  }

  // [v2.2.0.10] ONE COMPACT SET of the multi-set listing — Ticker ·
  // Cotação · Var % (the quote's essentials). The headers carry the
  // SAME data-tk-sort attrs, so a click on any set's column sorts
  // the whole listing and every set re-slices.
  // [v2.2.0.11] THE NOME COLUMN JOINS (the user's ask: "add name to
  // the sets of columns") — the company name ellipsizes in its own
  // cell (title carries the full read).
  // [v2.2.0.12] THE FULL COLUMN FAMILY (the user's ask: "add to
  // listagem completa, columns after name — Negócios and Volumes
  // (R$)") + the Cotação cell wears the SHARED price pill ("apply
  // price color scheme to Cotação") — Ticker · Nome · Negócios ·
  // Volumes (R$) · Cotação · Var %.
  function tkSetHtml(family, rows, from, to) {
    var h = '<div class="ticker-set-card">' +
      '<div class="ticker-set-name">Nº ' + from + '–' + to + '</div>' +
      '<table class="val-table cart-table ticker-set-table">' +
      '<thead><tr>' +
      '<th data-tk-sort="ticker" data-tk-family="' + family + '">Ticker' + tkArrow('ticker') + '</th>' +
      '<th data-tk-sort="name" data-tk-family="' + family + '">Nome' + tkArrow('name') + '</th>' +
      '<th class="th-num" data-tk-sort="trades" data-tk-family="' + family + '">Negócios' + tkArrow('trades') + '</th>' +
      '<th class="th-num" data-tk-sort="volume" data-tk-family="' + family + '">Volumes (R$)' + tkArrow('volume') + '</th>' +
      '<th class="th-num" data-tk-sort="close" data-tk-family="' + family + '">Cotação' + tkArrow('close') + '</th>' +
      '<th class="th-num" data-tk-sort="variation" data-tk-family="' + family + '">Var %' + tkArrow('variation') + '</th>' +
      '</tr></thead><tbody>';
    if (!rows.length) {
      h += '<tr><td colspan="6"><span class="muted">—</span></td></tr>';
    } else {
      rows.forEach(function(r) {
        h += '<tr>' +
            '<td><a href="/webui/company/' + encodeURIComponent(r.ticker) + '" title="' + valEsc(r.name || '') + '">' +
              tkPillHtml(r.ticker) + '</a></td>' +
            '<td class="ticker-set-name-cell" title="' + valEsc(r.name || '') + '">' + valEsc(r.name || '') + '</td>' +
            '<td class="val-val">' + valEsc(r.trades_br || '—') + '</td>' +
            '<td class="val-val">' + valEsc(r.volume_br || '—') + '</td>' +
            '<td class="val-val">' + homePricePill(r.price, r.close_br) + '</td>' +
            '<td class="val-val">' + tkVarHtml(r.variation_br) + '</td>' +
            '</tr>';
      });
    }
    return h + '</tbody></table></div>';
  }

  // [v2.2.0.10] THE SETS GRID — the page's slice split across N
  // side-by-side tables (each set its own vertical band of the slice).
  // [v2.2.0.11] each set rides its own named bordered card (the
  // position range header names the set: "Nº 1–25").
  function tkSetsHtml(family) {
    var rows = tkSortedRows(tkFilteredRows(family));
    var fs = famState(family);
    var slice = rows.slice((fs.page - 1) * PER_PAGE, fs.page * PER_PAGE);
    var perSet = Math.ceil(PER_PAGE / SETS);
    var first = (fs.page - 1) * PER_PAGE;
    var h = '<div class="ticker-list-sets">';
    for (var s = 0; s < SETS; s++) {
      // the header reads the set's NOMINAL range (an empty tail set
      // still names the band it would hold — the honest slice math
      // stays in the rows themselves).
      var from = first + s * perSet + 1;
      var to = first + (s + 1) * perSet;
      h += tkSetHtml(family, slice.slice(s * perSet, (s + 1) * perSet),
                     from, to);
    }
    return h + '</div>';
  }

  function tkTableHtml(family) {
    var rows = tkSortedRows(tkFilteredRows(family));
    var fs = famState(family);
    var pages = Math.max(1, Math.ceil(rows.length / PER_PAGE));
    if (fs.page > pages) fs.page = pages;
    var slice = rows.slice((fs.page - 1) * PER_PAGE,
                           fs.page * PER_PAGE);
    // [v2.2.0.12] THE SINGLE TABLE'S COLUMN ORDER follows the sets'
    // own family (the user's ask: the Negócios + Volumes (R$) read
    // rides AFTER the name; the trailing Volume column moved up next
    // to it — one order everywhere) + the Cotação cell wears the
    // shared price pill.
    var h = '<table class="val-table cart-table" id="ticker-list-table-' +
      family + '">' +
      '<thead><tr>' +
      '<th data-tk-sort="ticker" data-tk-family="' + family + '">Ticker' + tkArrow('ticker') + '</th>' +
      '<th data-tk-sort="name" data-tk-family="' + family + '">Nome' + tkArrow('name') + '</th>' +
      '<th class="th-num" data-tk-sort="trades" data-tk-family="' + family + '">Negócios' + tkArrow('trades') + '</th>' +
      '<th class="th-num" data-tk-sort="volume" data-tk-family="' + family + '">Volumes (R$)' + tkArrow('volume') + '</th>' +
      '<th class="th-num" data-tk-sort="close" data-tk-family="' + family + '" title="EOD · sem cotações ao vivo">Cotação' + tkArrow('close') + '</th>' +
      '<th class="th-num" data-tk-sort="variation" data-tk-family="' + family + '">Var %' + tkArrow('variation') + '</th>' +
      '</tr></thead><tbody>';
    if (!slice.length) {
      h += '<tr><td colspan="6"><span class="muted">Nenhum ativo nesta página — ajuste o filtro acima.</span></td></tr>';
    } else {
      slice.forEach(function(r) {
        h += '<tr>' +
          '<td><a href="/webui/company/' + encodeURIComponent(r.ticker) + '">' +
            tkPillHtml(r.ticker) + '</a></td>' +
          '<td>' + valEsc(r.name) + '</td>' +
          '<td class="val-val">' + valEsc(r.trades_br || '—') + '</td>' +
          '<td class="val-val">' + valEsc(r.volume_br || '—') + '</td>' +
          '<td class="val-val">' + homePricePill(r.price, r.close_br) + '</td>' +
          '<td class="val-val">' + tkVarHtml(r.variation_br) + '</td>' +
          '</tr>';
      });
    }
    return h + '</tbody></table>';
  }

  function tkCountHtml(family) {
    var fs = famState(family);
    var total = fs.rows.length;
    var shown = tkFilteredRows(family).length;
    var txt = (fs.filter || '').trim()
      ? shown + ' de ' + total + ' ativos'
      : total + ' ativos';
    var d = st.loaded[family] || {};
    if (d.session) txt += ' · pregão de ' + fmtDate(d.session);
    return txt;
  }

  function tkPagerHtml(family) {
    var fs = famState(family);
    var pages = Math.max(1,
      Math.ceil(tkFilteredRows(family).length / PER_PAGE));
    return '<button type="button" class="cart-btn" data-tk-page="prev" data-tk-family="' +
      family + '"' + (fs.page <= 1 ? ' disabled' : '') + '>‹</button>' +
      '<span class="ticker-list-count">página ' + fs.page +
      ' de ' + pages + '</span>' +
      '<button type="button" class="cart-btn" data-tk-page="next" data-tk-family="' +
      family + '"' + (fs.page >= pages ? ' disabled' : '') + '>›</button>';
  }

  // The sets/tables/pager/count trio re-renders ALONE on every
  // filter/sort/page step (the ranking grid and the head stay put).
  function renderListTable(family) {
    var sets = document.querySelector(
      '#ticker-rank-' + family + ' .ticker-list-sets');
    if (sets) sets.outerHTML = tkSetsHtml(family);
    var table = document.getElementById('ticker-list-table-' + family);
    if (table) table.outerHTML = tkTableHtml(family);
    var pager = document.getElementById('ticker-list-pager-' + family);
    if (pager) pager.innerHTML = tkPagerHtml(family);
    var count = document.getElementById('ticker-list-count-' + family);
    if (count) count.textContent = tkCountHtml(family);
  }

  // ── one category pane's whole render: grid + listing ──────────────
  function renderSection(family) {
    var pane = document.getElementById('ticker-rank-' + family);
    if (!pane) return;
    var data = st.loaded[family] || {};
    // [v2.2.0.10] the listing state is PER-FAMILY now (famState owns
    // it) — a re-render never resets another family's view.
    var cards = (data.cards || []).map(function(c) {
      // The 📊 ticker size — the same bucket the carteira's user cards
      // ride; a PageGrids RICH card (html body, draggable/resizable/
      // hideable like every grid card). [v2.2.0.12] the default rides
      // L · 3 cols (the user's ask: "make default L · 3 cols currently
      // M · 2 cols") — the ranking cards read best one wide column
      // per row on the widened page grids.
      return { id: 'rank-' + c.id, label: c.title,
               html: rankCardHtml(c), width: 'large', height: 4.5 };
    });
    var html = PageGrids.kpis('ticker:' + family, cards);
    // [v2.2.1.17] U7 — THE LISTING HEADER BOX (the user's ask: the 📋
    // title, the "333 ativos · pregão de 11/12/2026" count line and
    // the EOD note read inside ONE box with the page header's own
    // background — .ticker-sec-box owns the macro-header chrome).
    html += '<div class="ticker-sec-box">' +
      '<div class="cart-sec-head"><h3>📋 ' + valEsc(data.label || family) +
      ' — a listagem completa</h3>' +
      '<span class="ticker-list-count" id="ticker-list-count-' + family + '">' +
      esc(tkCountHtml(family)) + '</span></div>';
    if (data.note) {
      html += '<p class="fin-source-note">' + valEsc(data.note) + '</p>';
    }
    html += '</div>';
    var fs = famState(family);
    html += '<div class="ticker-list-head">' +
      '<input type="search" class="settings-input ticker-list-filter"' +
      ' id="ticker-list-filter-' + family + '" data-tk-family="' + family + '"' +
      ' placeholder="Filtrar por ticker ou nome…"' +
      ' aria-label="Filtrar a lista"' +
      (fs.filter ? ' value="' + esc(fs.filter) + '"' : '') + '></div>';
    // [v2.2.0.10] THE MULTI-SET GRID rides first (the wide-screen
    // read), the single full table under it (the narrow-screen read) —
    // the CSS breakpoint owns which one shows.
    html += tkSetsHtml(family);
    html += '<div class="cart-table-wrap">' + tkTableHtml(family) + '</div>';
    html += '<div class="ticker-list-pager" id="ticker-list-pager-' + family + '">' +
      tkPagerHtml(family) + '</div>';
    pane.innerHTML = html;
  }

  function loadSection(family) {
    if (FAMILIES.indexOf(family) < 0) return;
    var pane = document.getElementById('ticker-rank-' + family);
    if (!pane) return;
    // Idempotent per family — an already-loaded pane only re-renders.
    if (st.loaded[family]) { renderSection(family); return; }
    // [v2.2.0.10] the flight token is PER-FAMILY (the mercadoLoader
    // pattern's one-gen-per-page assumption broke the moment the four
    // panes started loading in parallel — the 4th bump killed the 1st
    // flight's render). Each family's token guards only its own pane.
    var gen = (st.gens[family] = (st.gens[family] || 0) + 1);
    fetch('/api/webui/ticker/section/' + family + '?_t=' + Date.now())
      .then(function(r) { return r.json(); })
      .then(function(data) {
        // a superseded flight renders nothing (the token guards the
        // rejection path too — see loadSection's catch).
        if (gen !== st.gens[family]) return;
        if (!data || data.status === 'error') {
          pane.innerHTML = '<div class="error">Erro: ' +
            esc((data && data.error) || 'resposta inválida') + '</div>';
          return;
        }
        st.loaded[family] = data;
        var fs = famState(family);
        var listing = data.listing || { rows: [], total: 0 };
        fs.rows = listing.rows || [];
        renderSection(family);
      })
      .catch(function(err) {
        if (gen !== st.gens[family]) return;
        pane.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
      });
  }

  // ── the 🔍 Busca pane ───────────────────────────────────────────────
  // [v2.2.0.10] THE REQUEST FENCE (the openai review's Ticker issue A):
  // loadFilters + runSearch carry a generation token — a STALE
  // response (an older search landing after a newer one) renders
  // nothing, so PETR can never overwrite VALE's fresher results.
  var searchGen = 0;
  // [v2.2.0.10] the vocab COLOR maps (the payload's colors/mkt_colors/
  // … dicts) cached pane-wide: the dropdowns paint their options and
  // the results table its v-pills from ONE store (a search without the
  // maps — an old cached response — keeps the last known palette
  // instead of losing the colors mid-session).
  var vocabColors = { MktNm: {}, SctyCtgyNm: {}, SgmtNm: {} };
  function vocabPill(col, v) {
    if (v === null || v === undefined || v === '')
      return '<span class="muted">—</span>';
    var c = (vocabColors[col] || {})[String(v)];
    if (!c) return valEsc(v);
    return '<span class="v-pill" style="border-color:' + c + ';color:' +
      c + ';background:' + c + '14">' + valEsc(v) + '</span>';
  }
  // [v2.2.0.10] NON-COMPANY instruments never become company links (the
  // openai review's Ticker issue B): the Busca catalog carries options,
  // forwards and every instrument the B3 lists — only a share-like
  // ticker (4-6 letters + 1-2 digits — ações, BDRs, ETFs, FIIs) owns a
  // company page; everything else renders as plain text.
  function companyLinkable(tk) {
    return /^[A-Z]{4,6}[0-9]{1,2}$/.test(String(tk || ''));
  }

  function tkFillSelect(id, values, colors) {
    var sel = document.getElementById(id);
    if (!sel) return;
    (values || []).forEach(function(v) {
      if (!v) return;
      var o = document.createElement('option');
      o.value = v;
      o.textContent = v;   // textContent — never innerHTML
      // [v2.2.0.10] THE OPTION'S OWN HUE (the user's ask: the color
      // scheme rides the search options too) — a colored left border
      // via the option's inline style (the one styling <option> accepts
      // cross-browser); the SELECT itself carries the chosen value's
      // color so the closed control reads the vocabulary too.
      var c = colors && colors[v];
      if (c) {
        o.style.color = c;
        o.style.fontWeight = '600';
      }
      sel.appendChild(o);
    });
  }

  function paintSelect(selId, colors) {
    var sel = document.getElementById(selId);
    if (!sel) return;
    function apply() {
      var c = (colors || {})[sel.value];
      sel.style.borderColor = c || '';
      sel.style.color = c || '';
      sel.style.fontWeight = c ? '600' : '';
    }
    apply();
    if (!sel._tkPainted) {
      sel._tkPainted = true;
      sel.addEventListener('change', apply);
    }
  }

  function loadFilters() {
    var gen = ++searchGen;
    fetch('/api/webui/ticker/filters?_t=' + Date.now())
      .then(function(r) { return r.json(); })
      .then(function(d) {
        if (gen !== searchGen) return;   // a newer request owns the pane
        if (!d || d.status !== 'ok') throw new Error('resposta inválida');
        tkFillSelect('ticker-s-mkt', d.mkts, d.mkt_colors);
        tkFillSelect('ticker-s-ctgy', d.ctgys, d.ctgy_colors);
        tkFillSelect('ticker-s-sgmt', d.sgmts, d.sgmt_colors);
        // [v2.2.0.10] cache the vocab maps for the RESULTS table too
        if (d.mkt_colors) vocabColors.MktNm = d.mkt_colors;
        if (d.ctgy_colors) vocabColors.SctyCtgyNm = d.ctgy_colors;
        if (d.sgmt_colors) vocabColors.SgmtNm = d.sgmt_colors;
        paintSelect('ticker-s-mkt', d.mkt_colors);
        paintSelect('ticker-s-ctgy', d.ctgy_colors);
        paintSelect('ticker-s-sgmt', d.sgmt_colors);
        // The unsynced-DB note (empty sets) rides the results area —
        // the pane still renders its "(todos)" placeholders.
        if (d.note) {
          var res = document.getElementById('ticker-s-results');
          if (res && !res.innerHTML) {
            res.innerHTML = '<p class="fin-source-note">' + valEsc(d.note) + '</p>';
          }
        }
      })
      .catch(function(err) {
        if (gen !== searchGen) return;
        // The selects keep their placeholders; the miss names itself.
        var res = document.getElementById('ticker-s-results');
        if (res) res.innerHTML = '<div class="error">Erro: ' +
          esc(err.message) + '</div>';
      });
  }

  function runSearch(ev) {
    if (ev && ev.preventDefault) ev.preventDefault();
    var box = document.getElementById('ticker-s-results');
    if (!box) return;
    var val = function(id) {
      var el = document.getElementById(id);
      return el ? String(el.value || '').trim() : '';
    };
    var q = val('ticker-s-q');
    var mkt = val('ticker-s-mkt');
    var ctgy = val('ticker-s-ctgy');
    var sgmt = val('ticker-s-sgmt');
    if (!q && !mkt && !ctgy && !sgmt) {
      // [v2.2.0.11] openai P1-2 — an EMPTY submit invalidates any
      // outstanding search (the early return used to leave an in-flight
      // older query's generation current, so its late landing painted
      // over this "🔎 Busque acima" prompt — the prompt was supposed to
      // own the pane). Bumping the token retires the stale flight.
      ++searchGen;
      // the service's own rule: an empty query never dumps the ~169K
      // instrument catalog — ask first, then receive.
      box.innerHTML = '<div class="cart-empty"><h3>🔎 Busque acima</h3>' +
        '<p>Digite um ticker, nome de empresa ou ISIN, ou escolha um ' +
        'filtro do catálogo (MktNm · SctyCtgyNm · SgmtNm).</p></div>';
      return;
    }
    // [v2.2.0.10] the request's own token — only the newest search
    // may paint the results (see loadFilters).
    var gen = ++searchGen;
    box.innerHTML = '<div class="loading">Buscando instrumentos…</div>';
    fetch('/api/webui/ticker/search?q=' + encodeURIComponent(q) +
          '&mkt=' + encodeURIComponent(mkt) +
          '&ctgy=' + encodeURIComponent(ctgy) +
          '&sgmt=' + encodeURIComponent(sgmt) + '&limit=200')
      .then(function(r) { return r.json(); })
      .then(function(d) {
        if (gen !== searchGen) return;   // a newer search owns the pane
        if (!d) throw new Error('resposta inválida');
        if (d.status === 'not_synced' || d.status === 'error') {
          box.innerHTML = '<div class="cart-empty"><h3>🔎 Instrumentos ' +
            'não sincronizados</h3><p>' + valEsc(d.error || '') + '</p></div>';
          return;
        }
        if (d.status !== 'ok') throw new Error('resposta inválida');
        // [v2.2.0.10] refresh the vocab maps from this response (the
        // colors map carries the DISTINCT values the results hold).
        if (d.colors) {
          if (d.colors.MktNm) vocabColors.MktNm = d.colors.MktNm;
          if (d.colors.SctyCtgyNm) vocabColors.SctyCtgyNm = d.colors.SctyCtgyNm;
          if (d.colors.SgmtNm) vocabColors.SgmtNm = d.colors.SgmtNm;
        }
        var rows = d.rows || [];
        if (!rows.length) {
          box.innerHTML = '<div class="cart-empty"><h3>Nenhum instrumento encontrado</h3>' +
            '<p>Ajuste o termo buscado ou os filtros do catálogo.</p></div>';
          return;
        }
        var cols = d.columns || [];
        var h = '<div class="cart-sec-head"><h3>🔎 ' + rows.length +
          ' resultado' + (rows.length > 1 ? 's' : '') + '</h3></div>' +
          '<div class="cart-table-wrap"><table class="val-table cart-table">' +
          '<thead><tr>';
        cols.forEach(function(c) {
          h += '<th' + (SEARCH_NUM_COLS[c] ? ' class="th-num"' : '') +
            '>' + valEsc(SEARCH_COLS[c] || c) + '</th>';
        });
        h += '</tr></thead><tbody>';
        rows.forEach(function(r) {
          h += '<tr>';
          cols.forEach(function(c) {
            if (c === 'TckrSymb') {
              var tk = String(r[c] == null ? '' : r[c]);
              // [v2.2.1.10] openai 5 — the FAMILY-AWARE pill: the
              // row's own SctyCtgyNm names the family (a receipt's
              // F-suffix paints the receipts' F variant, a stock
              // future the month shade) — the SAME hue the Extra
              // subtab wears; the global suffix scheme stays the
              // fallback for ordinary classes.
              h += '<td>' + (tk && companyLinkable(tk)
                ? '<a href="/webui/company/' + encodeURIComponent(tk) + '">' +
                  tkFamilyPillHtml(tk, r.SctyCtgyNm) + '</a>'
                : (tk
                    ? tkFamilyPillHtml(tk, r.SctyCtgyNm)
                    : '<span class="muted">—</span>')) + '</td>';
            } else if (SEARCH_PILL_COLS[c]) {
              // [v2.2.0.10] the vocab cells — the MktNm/Categoria/
              // Segmento values wear their palette pills (the user's
              // ask: the color scheme rides the table too).
              h += '<td>' + vocabPill(c, r[c]) + '</td>';
            } else if (SEARCH_NUM_COLS[c]) {
              h += '<td class="val-val ticker-isin-cell">' +
                (r[c] === null || r[c] === undefined || r[c] === ''
                  ? '<span class="muted">—</span>' : valEsc(r[c])) + '</td>';
            } else {
              h += '<td>' + (r[c] === null || r[c] === undefined ||
                             r[c] === ''
                ? '<span class="muted">—</span>' : valEsc(r[c])) + '</td>';
            }
          });
          h += '</tr>';
        });
        box.innerHTML = h + '</tbody></table></div>';
      })
      .catch(function(err) {
        if (gen !== searchGen) return;
        box.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
      });
  }

  // ── THE DELEGATED LISTING EVENTS — the sets/tables/pager re-render
  // their innerHTML on every step, so the listeners live on the ROOT
  // and the data-tk-* attrs carry the intent (data-tk-family,
  // data-tk-sort, data-tk-page) — fresh nodes keep working, no
  // re-wiring.
  root.addEventListener('input', function(ev) {
    var inp = ev.target && ev.target.closest
      ? ev.target.closest('.ticker-list-filter') : null;
    if (!inp) return;
    var family = inp.getAttribute('data-tk-family') || st.family;
    if (FAMILIES.indexOf(family) < 0) return;
    var fs = famState(family);
    fs.filter = inp.value || '';
    fs.page = 1;
    renderListTable(family);
  });
  root.addEventListener('click', function(ev) {
    var t = ev.target;
    if (!t || !t.closest) return;
    var btn = t.closest('[data-tk-page]');
    if (btn) {
      var bf = btn.getAttribute('data-tk-family') || st.family;
      if (FAMILIES.indexOf(bf) < 0) return;
      var fs2 = famState(bf);
      var pages = Math.max(1,
        Math.ceil(tkFilteredRows(bf).length / PER_PAGE));
      var dir = btn.getAttribute('data-tk-page');
      if (dir === 'prev') fs2.page = Math.max(1, fs2.page - 1);
      else if (dir === 'next') fs2.page = Math.min(pages, fs2.page + 1);
      renderListTable(bf);
      return;
    }
    var th = t.closest('th[data-tk-sort]');
    if (th) {
      var sf = th.getAttribute('data-tk-family') || st.family;
      if (FAMILIES.indexOf(sf) < 0) return;
      var key = th.getAttribute('data-tk-sort') || 'volume';
      if (st.sortKey === key) {
        st.sortDir = -st.sortDir;   // the same column toggles
      } else {
        st.sortKey = key;
        // strings open ascending (A→Z), numerics open descending
        // (biggest first — volume's own default).
        st.sortDir = (key === 'ticker' || key === 'name') ? 1 : -1;
      }
      famState(sf).page = 1;
      // [v2.2.0.10] a sort click repaints EVERY loaded family's
      // tables (the sort choice is shared — every pane's headers
      // echo it, and a hidden pane's stale table would otherwise
      // resurface sorted the old way on the next pill switch).
      FAMILIES.forEach(function(f) {
        if (st.loaded[f]) renderListTable(f);
      });
    }
  });

  // The busca form's submit (one listener — the form itself never
  // re-renders, only #ticker-s-results does).
  var form = document.getElementById('ticker-search-form');
  if (form) form.addEventListener('submit', runSearch);

  // ── the boot: the ACTIVE family's pane loads FIRST (the user is
  // looking at it), then the other three in the background (the pills
  // are server navigations — each settle re-boots on the fresh root).
  // [v2.2.0.10] THE EAGER FOUR (deepseek #9 — "the manager can only
  // manage the ACTIVE family's grid"): every family's pane registers
  // its PageGrids view the moment its data lands, so 🧩 Gerenciar Grid
  // lists all four categories without a pill pilgrimage (the server's
  // shared snapshot memo makes the three extra fetches cheap — ONE
  // cotahist walk feeds them all).
  if (FAMILIES.indexOf(st.family) >= 0) loadSection(st.family);
  FAMILIES.forEach(function(f) {
    if (f !== st.family) loadSection(f);
  });
  if (st.family === 'busca') {
    loadFilters();
    var q = document.getElementById('ticker-s-q');
    if (q) { try { q.focus(); } catch (e) { /* noop */ } }
  }
  // [v2.2.1.0] the Extra family — the non-common instruments (one
  // lazy pane + five sub-pills; the pills switch client-side with
  // pushState, the plain href carries a no-JS click).
  if (st.family === 'extra') initTickerExtra();
}

// ═══ [v2.2.1.0] 🏷️ Ticker → Extra — the non-common instruments ══════
// The user's ask: "make an Extra subtab in 🏷️Tickers just to show if
// any company has atm has STOCK FUTURE, RECEIPTS, RIGHTS, WARRANT and
// Block Trading — create subtab for each and display relevant info for
// each". One body + five sub-pills (data-extra-sub), ONE flight token
// per pane (the loadSection pattern — a superseded flight renders
// nothing), the count badges on every pill (the payload's counts).
var _tkExtraGen = 0;
var _TK_EXTRA_LABELS = { stock_futures: '📈 Stock Future',
                         receipts: '🧾 Receipts', rights: '⚖️ Rights',
                         warrants: '🎟️ Warrants',
                         block_trading: '🧊 Block Trading',
                         termo: '🧮 Termo',
                         after_hours: '🌙 After Hours' };
var _TK_EXTRA_NAMES = { stock_futures: 'stock futures',
                        receipts: 'recibos (receipts)',
                        rights: 'direitos de subscrição (rights)',
                        warrants: 'warrants',
                        block_trading: 'instrumentos de block trading',
                        termo: 'contrato a termo (EQUITY FORWARD)',
                        after_hours: 'negócio pós-pregão (after hours)' };

// [v2.2.1.4] THE SOURCE-DB RENDERER — the Extra family's two
// source-database subs (🧮 Termo · derivatives.db EQUITY FORWARD open
// positions, and 🌙 After Hours · after_hours.db post-market prints,
// market-wide, the latest session). The user's ask: "you didnt add
// after and term like the other extras". One renderer, one column
// family per sub; the same ticker-pill + mains-link vocabulary the
// generic catalog table rides; every numeric header sortable
// (val-sortable · the delegated initValTableSort listener).
function tkExtraSrcRender(data, body, rows) {
  var isTermo = data.sub === 'termo';
  var pill = function(color, text, tip) {
    if (!text || text === '—' || text === '' || text == null)
      return '<span class="muted">—</span>';
    if (!color) return valEsc(String(text));
    return '<span class="v-pill" style="border-color:' +
      safeColor(color) + ';color:' + safeColor(color) + ';background:' +
      safeColor(color) + '14"' + (tip ? ' title="' + valEsc(tip) + '"' : '') +
      '>' + valEsc(String(text)) + '</span>';
  };
  // [v2.2.1.9] THE TERMO VOCABULARY COLUMNS (the user's ask: "also
  // add Segmento - categoria - mercado - columns"): derivatives.db
  // owns the SEGMENTO (the termo's own SgmtNm); the categoria/mercado
  // read the class symbol's own instruments row (PETR4T → PETR4).
  var headCols = isTermo
    ? ['Termo', 'Empresa', 'Classe', 'Segmento', 'Categoria', 'Mercado',
       'Pregão', 'OI (contratos)', 'Qtd (ações)', 'Valor (R$)',
       'Preço/ação']
    : ['Ticker', 'Empresa', 'Pregão', 'Último', 'Osc.', 'Mín', 'Máx',
       'Preço médio', 'Qtd', 'Vol. (R$)'];
  var headNum = isTermo ? [6, 7, 8, 9, 10] : [2, 3, 4, 5, 6, 7, 8, 9];
  if (!rows.length) {
    body.innerHTML = '<div class="cart-empty"><h3>Nenhum ' +
      valEsc(_TK_EXTRA_NAMES[data.sub]) + '</h3><p>' +
      (data.db_missing
        ? 'A fonte (derivatives.db / after_hours.db) não foi encontrada ' +
          '— sincronize a fonte correspondente na página ' +
          '<a href="/webui/sync">Sincronização</a>.'
        : 'Nenhum registro na última sessão sincronizada da fonte — ' +
          'sincronize a fonte correspondente na página ' +
          '<a href="/webui/sync">Sincronização</a> se faltar dados.') +
      '</p></div>';
    return;
  }
  var companiesShown = {};
  rows.forEach(function(r) {
    companiesShown[r.name || r.ticker] = true;
  });
  var nCompanies = Object.keys(companiesShown).length;
  var h = '<div class="cart-sec-head"><h3>' + valEsc(data.label || '') +
    ' — ' + rows.length + ' registro' + (rows.length === 1 ? '' : 's') +
    ' · ' + nCompanies + ' empresa' + (nCompanies === 1 ? '' : 's') +
    (data.session_br
      ? ' <span class="muted">(pregão ' + valEsc(data.session_br) +
        ')</span>' : '') +
    '</h3></div>' +
    '<div class="cart-table-wrap"><table class="val-table cart-table">' +
    '<thead><tr>' + headCols.map(function(c, i) {
      return '<th class="' + (headNum.indexOf(i) >= 0 ? 'th-num ' : '') +
        'val-sortable">' + valEsc(c) + '<span class="th-arrow"></span></th>';
    }).join('') + '</tr></thead><tbody>' +
    rows.map(function(r) {
      var mains = r.mains || [];
      var mainHref = mains.length
        ? '/webui/company/' + encodeURIComponent(mains[0])
        : '/webui/company/' + encodeURIComponent(r.cls || r.ticker);
      var mainChips = mains.length
        ? ' <span class="tk-extra-mains">' + mains.map(function(m) {
            return '<a href="/webui/company/' + encodeURIComponent(m) +
              '" title="A página do ticker principal da empresa">' +
              valEsc(m) + '</a>';
          }).join('') + '</span>'
        : '';
      var nameCell = '<td class="cart-name" title="' + valEsc(r.name) +
        '">' + valEsc(r.name || '—') + mainChips + '</td>';
      var oscCls = r.osc_dir === 1 ? 'val-pos' :
                   (r.osc_dir === -1 ? 'val-neg' : '');
      if (isTermo) {
        return '<tr>' +
          '<td class="cart-tk"><a href="' + mainHref + '" title="' +
            (mains.length ? 'A página da empresa (' + mains.join(' · ') + ')'
                          : 'A página da empresa') + '">' +
            pill(r.ticker_color || r.root_color, r.ticker,
                 'O contrato a termo da classe ' + r.cls +
                 ' — toda a família do termo partilha a mesma cor (a ' +
                 'regra do T: a classe sob a letra nunca muda a cor)') +
            '</a></td>' +
          nameCell +
          '<td class="cart-tk"><a href="/webui/company/' +
            encodeURIComponent(r.cls) + '">' +
            pill(r.cls_color, r.cls,
                 'A classe-objeto (ON/PN/UNIT — a paleta por sufixo)') +
            '</a></td>' +
          // [v2.2.1.9] the vocabulary columns — the termo's own
          // segment + the class's categoria/mercado (— when the
          // catalog misses the class).
          '<td>' + pill(r.sgmt_color, r.sgmt,
                        'SgmtNm — o segmento do próprio termo') + '</td>' +
          '<td>' + pill(r.ctgy_color, r.ctgy,
                        'SctyCtgyNm — a categoria da classe-objeto') +
            '</td>' +
          '<td>' + pill(r.mkt_color, r.mkt,
                        'MktNm — o mercado da classe-objeto') + '</td>' +
          '<td class="val-val">' + valEsc(data.session_br || '—') + '</td>' +
          '<td class="val-val" data-sort-value="' + (r.oi || 0) + '">' +
            valEsc(r.oi_br) + '</td>' +
          '<td class="val-val" data-sort-value="' + (r.qty || 0) + '">' +
            valEsc(r.qty_br) + '</td>' +
          '<td class="val-val" data-sort-value="' + (r.val || 0) + '">' +
            valEsc(r.val_br) + '</td>' +
          '<td class="val-val"' +
            (r.per != null ? ' data-sort-value="' + r.per + '"' : '') +
            '>' + valEsc(r.per_br) + '</td></tr>';
      }
      return '<tr>' +
        '<td class="cart-tk"><a href="' + mainHref + '" title="' +
          (mains.length ? 'A página da empresa (' + mains.join(' · ') + ')'
                        : 'A página da empresa') + '">' +
          // [v2.2.1.9] the REGULAR scheme (the user's ask: "apply
          // regular color schme for tickers, its just a random rainbow
          // at the moment") — the class suffix (3/4/11/31-39…) paints
          // the same palette every table rides; a class the palette
          // doesn't know reads the neutral mono (never the rainbow).
          (r.suffix_color
            ? pill(r.suffix_color, r.ticker,
                   'A classe que negociou no after-market — o sufixo ' +
                   'pinta a cor (3 ON · 4 PN · 11 unit · 31-39 BDR)')
            : valEsc(r.ticker)) + '</a></td>' +
        nameCell +
        '<td class="val-val">' + valEsc(data.session_br || '—') + '</td>' +
        '<td class="val-val"' + (r.last != null
            ? ' data-sort-value="' + r.last + '"' : '') + '>' +
          (r.last_pill ? homePricePill(r.last_pill, r.last_br)
                       : '<span class="muted">—</span>') + '</td>' +
        '<td class="val-val"' + (oscCls ? ' style="font-weight:600"' : '') +
          (r.osc != null ? ' data-sort-value="' + r.osc + '"' : '') + '>' +
          (oscCls ? '<span class="' + oscCls + '">' +
            valEsc(r.osc_br) + '</span>' : '<span class="muted">—</span>') +
          '</td>' +
        '<td class="val-val"' + (r.min != null
            ? ' data-sort-value="' + r.min + '"' : '') + '>' +
          valEsc(r.min_br || '—') + '</td>' +
        '<td class="val-val"' + (r.max != null
            ? ' data-sort-value="' + r.max + '"' : '') + '>' +
          valEsc(r.max_br || '—') + '</td>' +
        '<td class="val-val"' + (r.avg != null
            ? ' data-sort-value="' + r.avg + '"' : '') + '>' +
          valEsc(r.avg_br || '—') + '</td>' +
        '<td class="val-val" data-sort-value="' + (r.qty || 0) + '">' +
          valEsc(r.qty_br || '—') + '</td>' +
        '<td class="val-val" data-sort-value="' + (r.vol || 0) + '">' +
          valEsc(r.vol_br || '—') + '</td></tr>';
    }).join('') + '</tbody></table></div>' +
    '<p class="fin-source-note">' + valEsc(data.src_note || '') +
    ' · tabela do ÚLTIMO pregão sincronizado de cada fonte' +
    ' [v2.2.1.4]</p>';
  // [v2.2.1.10] THE MARKET EVOLUTION (the user's termo 2.png kind) —
  // the termo sub's own chart card rides ABOVE the table: Σ Contratos
  // (área amarela, eixo esq.) × Σ Valor (R$, eixo dir.), mounted
  // through the same generic renderValChart every chart section rides.
  if (isTermo && data.chart) {
    h = '<div class="chart-section fin-chart-card">' +
      '<div class="chart-header"><div class="reg-title">' +
      valEsc(data.chart_title || 'Evolução do termo — mercado') +
      '</div></div>' +
      (data.chart_note
        ? '<div class="val-desc">' + valEsc(data.chart_note) + '</div>'
        : '') +
      '<div class="chart-container" style="height:340px">' +
      '<canvas id="tk-extra-termo-chart"></canvas></div></div>' + h;
  }
  body.innerHTML = h;
  if (isTermo && data.chart) {
    var _tChart = document.getElementById('tk-extra-termo-chart');
    if (_tChart) renderValChart(_tChart, data.chart);
  }
}

function tkExtraRender(data) {
  var body = document.getElementById('ticker-extra-body');
  if (!body) return;
  var rows = (data && data.rows) || [];
  var counts = (data && data.counts) || {};
  // the five pills repaint with their live count badges (the payload
  // carries all five — one fetch answers the whole bar).
  var nav = document.getElementById('ticker-extra-subs');
  if (nav) {
    Array.prototype.forEach.call(
      nav.querySelectorAll('a[data-extra-sub]'), function(a) {
        var k = a.getAttribute('data-extra-sub');
        var badge = counts[k] != null ? counts[k] : '';
        var span = a.querySelector('.tk-extra-count');
        if (span) span.remove();
        if (badge !== '' && badge !== null) {
          var s = document.createElement('span');
          s.className = 'tk-extra-count';
          s.textContent = String(badge);
          a.appendChild(s);
        }
      });
  }
  // [v2.2.1.4] THE SOURCE-DB SUBS — 🧮 Termo (derivatives.db) and 🌙
  // After Hours (after_hours.db) carry their own column families (OI ·
  // Qtd · Valor · Preço/ação; Último · Mín · Máx · Médio …) — never the
  // catalog's Exercício/Vencimento/ISIN set. The dedicated renderer
  // owns them (the same pill/ticker-link vocabulary the generic table
  // rides) and its own empty state (a missing/empty source DB is not a
  // "catálogo" miss).
  if (data.sub === 'termo' || data.sub === 'after_hours') {
    tkExtraSrcRender(data, body, rows);
    return;
  }
  if (!rows.length) {
    body.innerHTML = '<div class="cart-empty"><h3>Nenhum ' +
      valEsc(_TK_EXTRA_NAMES[data && data.sub] || 'instrumento') +
      ' no catálogo</h3><p>A categoria existe no vocabulário da B3 ' +
      'mas o catálogo sincronizado (fonte b3-api-instruments) não ' +
      'carrega nenhum instrumento dela agora — sincronize a fonte ' +
      'na página <a href="/webui/sync">Sincronização</a> se faltar ' +
      'catálogo.</p></div>';
    return;
  }
  // [v2.2.1.1] THE REAL-DATA PASS (the user's report on every Extra
  // subtab: "headers are not alighed with data on table / apply color
  // scheme to Segmento and Mercado / make new column with ISIN - apply
  // color scheme / data from columns Empresa Ativo-objeto Exercício
  // Vencimento Tipo Estilo are missing"):
  //  · THE ALIGNMENT — the numeric/date columns wear th-num on the
  //    header AND val-val on the cell.
  //  · THE VOCABULARY PILLS — Segmento · Mercado · ISIN ride the
  //    payload's own palette colors (the same skills/_colors/vocab.py
  //    homes the Busca pane rides) as v-pills.
  //  · THE TRUNCATION HONESTY — the header reads the REAL total and
  //    the note names the shown cap when the table truncates.
  // [v2.2.1.2] THE COMPACT PASS (the user's own asks):
  //  · NEGOCIAÇÃO SPLIT — "split Negociação into start and end
  //    columns instead of both in negociação" (Início/Fim, the
  //    31/12/9999 sentinel reading '—').
  //  · ONLY WITH QUOTE — "i think we should only display if the
  //    entries that has data in Último / Osc. / Vol. (R$) columns -
  //    but also say total of entries" — the default view keeps the
  //    entries that OWN a quote and the header names BOTH counts;
  //    the toggle shows every entry again.
  //  · SORTABLE — "make the tables sortable": every header wears
  //    val-sortable (initValTableSort's own PT-BR parsers) and the
  //    numeric cells carry data-sort-value so the sort is exact.
  //  · MAIN-TICKER LINKS — "after Empresa we should try to link to
  //    the real company MAIN Ticker not just the TckrSymb for that
  //    security" (ABEVO → ABEV3 · ITUB → ITUB3+ITUB4 · KLBNI →
  //    KLBN3/4/11 — the payload's own mains map).
  //  · THE CALM COLORS — "solor scheme for Ticker and ISIN are
  //    strange for all extra pages": the ticker pill keys the ISSUER
  //    ROOT (one hue per family) and the ISIN paints only when its
  //    type code is known (no more whole-string hash rainbow).
  var total = (data.total != null) ? data.total : rows.length;
  var shown = data.shown != null ? data.shown : rows.length;
  var withQuote = rows.filter(function(r) {
    return r.has_own_quote;
  });
  var showAll = body.getAttribute('data-tkextra-all') === '1';
  var view = showAll ? rows : withQuote;
  var vPill = function(color, text, tip) {
    if (!text || text === '—' || text === '' || text == null)
      return '<span class="muted">—</span>';
    if (!color) return valEsc(String(text));
    return '<span class="v-pill" style="border-color:' + safeColor(color) +
      ';color:' + safeColor(color) + ';background:' + safeColor(color) +
      '14"' + (tip ? ' title="' + valEsc(tip) + '"' : '') + '>' +
      valEsc(String(text)) + '</span>';
  };
  // the header's own honest counts — the QUOTED entries lead and the
  // TOTAL rides beside them ("N com negócio de M instrumentos")
  var headCount = (showAll || withQuote.length === rows.length)
    ? (total + ' instrumento' + (total === 1 ? '' : 's'))
    : (withQuote.length + ' com negócio de ' + total +
       ' instrumento' + (total === 1 ? '' : 's'));
  var companiesShown = {};
  view.forEach(function(r) {
    companiesShown[r.name || r.ticker] = true;
  });
  var nCompanies = Object.keys(companiesShown).length;
  // [v2.2.1.9] THE PER-SUB COLUMN SET (the user's asks): the futures
  // drop Exercício/Tipo/Estilo (Vencimento stays), the receipts/
  // warrants/block drop Exercício/Vencimento/Tipo/Estilo, the RIGHTS
  // keep their full read (no removal asked) — and EVERY sub gains the
  // CATEGORIA column between Segmento and Mercado (the SctyCtgyNm
  // vocabulary pill — the same palette Segmento/Mercado ride).
  var _TK_MID_DEFS = {
    underlying: { h: 'Ativo-objeto' },
    exercise: { h: 'Exercício', num: true },
    expiry: { h: 'Vencimento', num: true },
    opt_type: { h: 'Tipo' },
    opt_style: { h: 'Estilo' }
  };
  // [v2.2.1.12] THE RIGHTS' OWN SLIM SET (the user's ask: "remove
  // columns exercicio - vencimento - tipo - estilo") — the rights
  // table rides the same compact mid set as receipts/warrants.
  var _TK_MIDS = {
    stock_futures: ['underlying', 'expiry'],
    receipts: ['underlying'],
    rights: ['underlying'],
    warrants: ['underlying'],
    block_trading: ['underlying']
  };
  var mids = _TK_MIDS[data.sub] || _TK_MIDS.stock_futures;
  // the ticker pill's color — the FAMILY hue first ([v2.2.1.9] the
  // user's rules: futures = the month-shade orange ramp; receipts/
  // rights/warrants/block = the family hue, the F variant surpassing
  // the odd-lot rule), the issuer root as the fallback.
  var tkColor = function(r) {
    return r.ticker_color || r.root_color || '#888';
  };
  var h = '<div class="cart-sec-head"><h3>' +
    valEsc(data.label || '') + ' — ' + headCount + ' · ' + nCompanies +
    ' empresa' + (nCompanies === 1 ? '' : 's') + '</h3>' +
    (withQuote.length && withQuote.length !== rows.length
      ? '<button type="button" class="range-btn tk-extra-filter" ' +
        'data-tkextra-toggle="1">' +
        (showAll ? '📉 Só com negócio' : '📈 Mostrar todos') +
        '</button>' : '') +
    '</div>' +
    '<div class="cart-table-wrap"><table class="val-table cart-table">' +
    '<thead><tr>' +
    // [v2.2.1.12] THE ALIGNMENT FIX — every column whose cells wear
    // val-val (right-aligned mono: Exercício · Vencimento · ISIN ·
    // Início · Fim · Último · Osc. · Vol.) carries th-num on its
    // header too, so the header sits over its own data (the user's
    // report: "lots of table headers and data are not aligned").
    ['Ticker', 'Empresa'].concat(
      mids.map(function(k) {
        return { h: _TK_MID_DEFS[k].h,
                 num: !!_TK_MID_DEFS[k].num };
      }),
      [{ h: 'ISIN', num: true }, { h: 'Segmento' },
       { h: 'Categoria' }, { h: 'Mercado' }, { h: 'Início', num: true },
       { h: 'Fim', num: true }, { h: 'Último', num: true },
       { h: 'Osc.', num: true }, { h: 'Vol. (R$)', num: true }]
    ).map(function(c) {
      return '<th class="' + (c.num ? 'th-num ' : '') +
        'val-sortable">' + valEsc(c.h) +
        '<span class="th-arrow"></span></th>';
    }).join('') + '</tr></thead><tbody>' +
    view.map(function(r) {
      var oscCls = r.osc_dir === 1 ? 'val-pos' :
                   (r.osc_dir === -1 ? 'val-neg' : '');
      // [v2.2.1.2] the session tooltip — the pregão's own date and
      // the block-lot's via provenance (a borrowed underlying quote
      // never reads as the lot's own negócio; a stale trades.db never
      // reads as today).
      var sesTip = r.session_br
        ? ('Pregão de ' + valEsc(r.session_br) +
           ' — a última sessão sincronizada (b3-api-trades).' +
           (r.quote_via ? ' Preço do ATIVO-OBJETO — o lote não tem ' +
            'negócio próprio no pregão.' : ''))
        : '';
      // [v2.2.1.2] the MAIN-ticker link — the instrument's own page
      // resolves nothing useful (ABEVOQ26); the company's MAIN ticker
      // is the real door (the user's ask: "link to the real company
      // MAIN Ticker not just the TckrSymb for that security").
      var mains = r.mains || [];
      var mainHref = mains.length
        ? '/webui/company/' + encodeURIComponent(mains[0])
        : '/webui/company/' + encodeURIComponent(r.ticker);
      var mainChips = mains.length
        ? ' <span class="tk-extra-mains">' + mains.map(function(m) {
            return '<a href="/webui/company/' + encodeURIComponent(m) +
              '" title="A página do ticker principal da empresa">' +
              valEsc(m) + '</a>';
          }).join('') + '</span>'
        : '';
      // the per-column cell builder — one entry per rendered column
      // (the per-sub set above owns WHICH columns exist).
      var _midCell = function(k) {
        if (k === 'underlying') {
          return '<td class="cart-tk">' +
            (r.underlying && r.underlying !== '—'
              ? '<a href="/webui/company/' +
                encodeURIComponent(r.underlying) + '">' +
                valEsc(r.underlying) + '</a>'
              : '<span class="muted">—</span>') + '</td>';
        }
        if (k === 'exercise') {
          return '<td class="val-val"' + (r.exercise && r.exercise !== '—'
            ? ' data-sort-value="' +
              valEsc(r.exercise.replace(/[^\d,-]/g, '')
                .replace('.', '').replace(',', '.')) + '"' : '') + '>' +
            valEsc(r.exercise) + '</td>';
        }
        if (k === 'expiry') {
          return '<td class="val-val">' + valEsc(r.expiry) + '</td>';
        }
        if (k === 'opt_type') return '<td>' + valEsc(r.opt_type) + '</td>';
        return '<td>' + valEsc(r.opt_style) + '</td>';
      };
      var cells = [
        // the ticker pill — the FAMILY hue (the month-shade ramp on
        // the futures, the family single hue on the rest; an
        // F-suffixed symbol paints the family's F variant).
        '<td class="cart-tk"><a href="' + mainHref + '" title="' +
          (mains.length
            ? 'A página da empresa (' + mains.join(' · ') + ')'
            : 'A página da empresa') + '">' +
          '<span class="v-pill" style="border-color:' +
          safeColor(tkColor(r)) + ';color:' + safeColor(tkColor(r)) +
          ';background:' + safeColor(tkColor(r)) + '14" title="' +
          valEsc(r.ticker) + ' — a família do instrumento pinta a cor">' +
          valEsc(r.ticker) + '</span></a></td>',
        '<td class="cart-name" title="' + valEsc(r.name) + '">' +
          valEsc(r.name) + mainChips + '</td>'
      ].concat(
        mids.map(function(k) { return _midCell(k); }),
        [
          '<td class="val-val">' + vPill(r.isin_color, r.isin,
            'ISIN — o código do instrumento (a paleta por tipo pinta o ' +
            'valor quando o código carrega um tipo conhecido)') + '</td>',
          '<td>' + vPill(r.sgmt_color, r.sgmt,
            'SgmtNm — o segmento de negociação') + '</td>',
          '<td>' + vPill(r.ctgy_color, r.ctgy,
            'SctyCtgyNm — a categoria do instrumento') + '</td>',
          '<td>' + vPill(r.mkt_color, r.mkt,
            'MktNm — o mercado') + '</td>',
          '<td class="val-val">' + valEsc(r.trading_start || '—') + '</td>',
          '<td class="val-val">' + valEsc(r.trading_end || '—') + '</td>',
          '<td class="val-val"' + (sesTip ? ' title="' + sesTip + '"' : '') +
            '>' + (r.last_pill
            ? homePricePill(r.last_pill, r.last_br)
            : '<span class="muted">—</span>') + '</td>',
          '<td class="val-val"' + (oscCls ? ' style="font-weight:600"' : '') +
            (sesTip ? ' title="' + sesTip + '"' : '') + '>' +
            (r.last_br && r.last_br !== '—' && r.osc_br && r.osc_br !== '—'
              ? '<span class="' + oscCls + '">' + valEsc(r.osc_br) + '</span>'
              : '<span class="muted">—</span>') + '</td>',
          '<td class="val-val"' + (sesTip ? ' title="' + sesTip + '"' : '') +
            '>' + valEsc(r.vol_br || '—') + '</td>'
        ]).join('');
      return '<tr>' + cells + '</tr>';
    }).join('') + '</tbody></table></div>' +
    '<p class="fin-source-note">Catálogo B3 (Instruments.db — fonte ' +
    'b3-api-instruments, deduplicado por ticker + segmento — o ' +
    'catálogo é um snapshot diário) · Último · Osc. % · Vol. R$ do ' +
    'último pregão da fonte b3-api-trades (trades.db) quando o ' +
    'instrumento negociou · o ticker abre a página do ticker ' +
    'PRINCIPAL da empresa (ABEVOQ26 → ABEV3) e os chips após a ' +
    'Empresa listam os principais (ITUB3 · ITUB4)' +
    (total > shown ? ' · mostrando os primeiros ' + shown + ' de ' +
      total + ' instrumentos' : '') +
    (withQuote.length && withQuote.length !== rows.length && !showAll
      ? ' · ' + (rows.length - withQuote.length) + ' sem negócio no ' +
        'último pregão ocultos (o botão acima mostra todos)' : '') +
    ' [v2.2.1.2]</p>';
  body.innerHTML = h;
  // the filter toggle — the view flips without a refetch (the payload
  // carries every row with its has_own_quote flag)
  var tog = body.querySelector('[data-tkextra-toggle]');
  if (tog) tog.addEventListener('click', function() {
    body.setAttribute('data-tkextra-all',
      body.getAttribute('data-tkextra-all') === '1' ? '0' : '1');
    tkExtraRender(data);
  });
}

function loadTickerExtra(sub) {
  var body = document.getElementById('ticker-extra-body');
  if (!body) return;
  var want = sub || body.getAttribute('data-sub') || 'stock_futures';
  body.setAttribute('data-sub', want);
  var gen = ++_tkExtraGen;
  body.innerHTML = '<span class="loading">⏳ Carregando ' +
    valEsc(_TK_EXTRA_LABELS[want] || '') + '…</span>';
  fetch('/api/webui/ticker/section/extra?sub=' + encodeURIComponent(want) +
        '&_t=' + Date.now())
    .then(function(r) { return r.json(); })
    .then(function(data) {
      if (gen !== _tkExtraGen) return;   // a superseded flight renders nothing
      if (!data || data.status === 'error' || data.status === 'not_synced') {
        body.innerHTML = '<div class="error">' +
          esc((data && data.error) || 'resposta inválida') + '</div>';
        return;
      }
      tkExtraRender(data);
    })
    .catch(function(err) {
      if (gen !== _tkExtraGen) return;
      body.innerHTML = '<div class="error">Erro: ' + esc(err.message) + '</div>';
    });
}

function initTickerExtra() {
  var body = document.getElementById('ticker-extra-body');
  if (!body || body._booted) return;
  body._booted = true;
  var nav = document.getElementById('ticker-extra-subs');
  if (nav) {
    nav.addEventListener('click', function(e) {
      var a = e.target && e.target.closest
        ? e.target.closest('a[data-extra-sub]') : null;
      if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.button === 1)
        return;
      var sub = a.getAttribute('data-extra-sub');
      if (!sub) return;
      e.preventDefault();
      Array.prototype.forEach.call(
        nav.querySelectorAll('a[data-extra-sub]'), function(b) {
          b.classList.toggle('active', b === a);
        });
      try {
        history.pushState({ webuiNav: 'self' }, '',
          '/webui/ticker/extra' + (sub === 'stock_futures' ? ''
            : '?sub=' + encodeURIComponent(sub)));
      } catch (err) { /* noop */ }
      loadTickerExtra(sub);
    });
    window.addEventListener('popstate', function(e) {
      if (e.state && e.state.webuiNav === 'self' && body) {
        var sub = 'stock_futures';
        try {
          var v = new URLSearchParams(window.location.search).get('sub');
          if (v) sub = v;
        } catch (err) { /* noop */ }
        Array.prototype.forEach.call(
          nav.querySelectorAll('a[data-extra-sub]'), function(b) {
            b.classList.toggle('active',
              b.getAttribute('data-extra-sub') === sub);
          });
        loadTickerExtra(sub);
      }
    });
  }
  loadTickerExtra(body.getAttribute('data-sub') || 'stock_futures');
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
  // [v2.2.0.6] the screener's own page grid (the mono-value styling
  // stays: a sector median reads as a number, the .scr-kpis font).
  return '<div class="scr-kpis">' +
    PageGrids.kpis('tools:screener', data.kpis || []) + '</div>';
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
  // [v2.1.15] mistral F6 — THE 45s ABORT BUDGET: the home payload
  // builds its cards sequentially, and a card that HANGS (no
  // exception, just slow) used to spin the grid forever with no way to
  // tell it apart from a dead server. The abort names the honest next
  // step (the server keeps building in the background — the [webui]
  // slow card log line tells the story; a retry collects the finished
  // build from the payload cache).
  var ctl = ('AbortController' in window) ? new AbortController() : null;
  var kill = ctl ? setTimeout(function() {
    try { ctl.abort(); } catch (e) { /* noop */ }
  }, 45000) : null;
  fetch('/api/webui/home?_t=' + Date.now(), ctl ? { signal: ctl.signal } : undefined)
    .then(function(r) { return r.json(); })
    .then(function(data) {
      if (kill) clearTimeout(kill);
      req.done = true;
      renderHome(grid, data);
    })
    .catch(function(err) {
      if (kill) clearTimeout(kill);
      if (_homeReq === req) _homeReq = null;   // allow a later trigger to retry
      var msg = (err && err.name === 'AbortError')
        ? '<div class="error">⏱️ O painel demorou mais de 45s para ' +
          'responder — provavelmente um card lento (o 📜 Log do sistema ' +
          'carrega a linha <b>[webui] slow card</b> com o culpado). ' +
          '<button class="cart-btn" onclick="loadHomeData()">Tentar novamente</button></div>'
        : '<div class="error">Erro: ' + esc(err.message) + '</div>';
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

// [v2.1.15.4] THE DOT'S OWN HONESTY VARIANT (deepseek 3) — a
// memo-served live quote 60–150s old wears the GRAY dot ("última
// cotação de há alguns instantes — aguarda re-leitura"), never the
// green "● ao vivo": one helper, both flags, every renderer (the
// ranking rows, the index-card rows, the ticker cards).
function liveDotHtml(o, liveTip, staleTip) {
  if (o && o.stale) {
    return '<span class="live-dot is-stale" title="' +
      valEsc(staleTip || 'cotação ao vivo de há alguns instantes — aguarda re-leitura') +
      '">●</span>';
  }
  if (o && o.live) {
    return '<span class="live-dot" title="' +
      valEsc(liveTip || 'cotação ao vivo (Yahoo/TradingView)') + '">●</span>';
  }
  // [v2.2.0.6] THE 🔴 RING (the user's ask: “add 🔴 to the tickers on
  // the KPI, etc that arent with LIVE quotes from yahoo and
  // tradingview”) — a ticker the live chain never answered wears the
  // hollow red ring INSTEAD of nothing, so every card answers the
  // “is this number live?” question at a glance: ● green = live,
  // ● gray = live-ish (memo age), ○ red = not on the live chain (the
  // base read — último fechamento/dado disponível).
  return '<span class="live-dot is-nolive" title="Sem cotação ao vivo (Yahoo/TradingView) — último dado disponível"></span>';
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
  // [v2.1.15.2] the LIVE dot — a small green dot beside the ticker when
  // the row's close/variation came from the b3_quotes chain this refresh
  // (the user's "add LIVE quotes for cards"). A row without it reads the
  // cotahist EOD (the honest fallback when the chain didn't answer).
  // [v2.1.15.3] the dot rides IN FRONT of the ticker (the user's ask:
  // "it was supposed to be in front of the tickers") and the ticker
  // column widened to hold dot + pill on ONE line (the old 56px column
  // wrapped the dot UNDER the ticker).
  // [v2.1.15.4] the STALE twin (deepseek 3) — a memo-served quote
  // 60–150s old wears the GRAY dot instead.
  var liveDot = liveDotHtml(item);
  return '<a class="ticker-row' + (item.live ? ' is-live' : '') + '" href="/webui/company/' +
         encodeURIComponent(item.ticker) + '" title="' + infoTip + '">' +
    '<span class="tk">' + liveDot + tkPillHtml(item.ticker) + '</span>' +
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

// [v2.1.15.5] THE ⭐ CARTEIRAS CARD — one card per starred account
// (the user's ask: "display on header daily gain and list of all the
// assets Tickers, volume, Live quotes $ and % like apply color schemes
// like the other cards; create one card per ⭐ account; similar to 🃏
// Cards de ranking"). The header strip reads the account's day gain in
// R$ and % (the same Σ qty × (cotação − fech. anterior) the LIVE/
// Diário read serves, colored by tone); the rows are the ranking row
// family verbatim — the live dot, the price pill, the signed % and
// the position as the row's extra (tooltip: qty × price).
function homeStarCard(card, width, entry) {
  var h = '<div class="home-card home-card-star painel-w-' + valEsc(width || 'medium') +
    '" data-painel-key="' +
    esc(String(card.key != null ? card.key : '')) + '" data-painel-id="star:' +
    esc(String(card.account_id != null ? card.account_id
      : (card.key != null ? card.key : ''))) + '">';
  h += painelDragHandle();
  h += painelResizeHandle();
  h += painelHideHandle();
  h += '<div class="home-card-head"><div class="home-card-title">' +
       valEsc(card.title) + '</div>';
  // the header's DAY-GAIN strip — colored by tone (the same val-pos/
  // val-neg scheme every signed number on the page wears).
  var toneCls = card.tone === 'pos' ? 'val-pos'
    : (card.tone === 'neg' ? 'val-neg' : 'val-zero');
  if (card.gain_brl) {
    h += '<div class="home-star-gain"><span class="home-star-gain-lbl">' +
      // [v2.1.15.7] deepseek #4 — a fully-EOD book names its SESSION
      // ("08/12 · fechamento") instead of a "hoje" carrying the last
      // pregão's move; the server ships gain_lbl ("hoje" whenever any
      // row is live-served).
      valEsc(card.gain_lbl || 'hoje') + '</span> <span class="' + toneCls + '"><b>' +
      valEsc(card.gain_brl) + '</b></span>' +
      (card.gain_pct
        ? ' <span class="' + toneCls + '">' + valEsc(card.gain_pct) + '</span>'
        : '') + '</div>';
  } else {
    h += '<div class="home-star-gain"><span class="home-star-gain-lbl">' +
      valEsc(card.gain_lbl || 'hoje') + '</span> <span class="muted">—</span></div>';
  }
  if (card.subtitle) {
    h += '<div class="home-card-sub">' + valEsc(card.subtitle) + '</div>';
  }
  h += '</div>';
  if (card.error) {
    h += '<div class="home-card-error">' + valEsc(card.error) + '</div>';
  } else if (card.empty) {
    h += '<div class="muted home-card-empty">' + valEsc(card.empty) + '</div>';
  } else if (card.items && card.items.length) {
    // the rows select rides the ⭐ cards too (the entry's opts.rows —
    // the same per-widget control the 🃏 rankings carry).
    var rowsN = (entry && entry.opts) ? parseFloat(entry.opts.rows) : NaN;
    var rows = (isFinite(rowsN) && rowsN >= 1 && rowsN <= 20)
      ? card.items.slice(0, Math.floor(rowsN)) : card.items;
    h += '<div class="home-card-scroll">' +
      rows.map(homeTickerRow).join('') + '</div>';
  } else {
    h += '<div class="muted home-card-empty">Sem dados</div>';
  }
  // [v2.2.0.2] THE 🔥 HEATMAP, PER ⭐ CARTEIRA (the roadmap item):
  // the account's own proventos year×month grid under the tickers —
  // the "which months pay me" seasonality read on the Painel itself.
  if (card.heatmap && card.heatmap.years && card.heatmap.years.length) {
    var hm = card.heatmap;
    var MO = ['J','F','M','A','M','J','J','A','S','O','N','D'];
    var hmx = hm.max || 1;
    h += '<div class="home-star-heat">' +
      '<div class="home-star-heat-title" title="Proventos recebidos por mês (data de pagamento) — a sazonalidade desta conta">🔥 Proventos por mês</div>' +
      '<table class="home-star-heat-tbl"><tbody>' +
      hm.years.slice(0, 3).map(function(y) {
        var cells = hm.cells[y] || [];
        return '<tr><td class="home-star-heat-yr">' + valEsc(String(y)) + '</td>' +
          MO.map(function(m, mi) {
            var v = cells[mi];
            if (!v) return '<td class="home-star-heat-cell is-empty">·</td>';
            var pct = Math.round(16 + 62 * Math.min(1, v / hmx));
            var brl = String(Math.round(v * 100) / 100)
              .replace('.', ',');
            return '<td class="home-star-heat-cell" style="background:color-mix(in srgb, var(--color-success) ' +
              pct + '%, transparent)" title="' + valEsc(String(y)) + ' · ' +
              valEsc(MO[mi]) + ': R$ ' + valEsc(brl) +
              '">' + valEsc(m) + '</td>';
          }).join('') + '</tr>';
      }).join('') + '</tbody></table></div>';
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
  // [v2.1.15.2] the LIVE dot — a small green dot on the ticker line when
  // the card's close/variation came from the b3_quotes chain this refresh
  // (the user's "update card to also use LIVE quotes"). The 52-week range
  // / volume / trades stay COTAHIST (the live chain carries none).
  // [v2.1.15.4] the dot rides IN FRONT of the ticker (the user's
  // consistency ask — "like 📈 KPIs macro and 🃏 Cards de ranking")
  // and the STALE variant (deepseek 3) wears gray when the memo-served
  // quote is 60–150s old.
  var liveDot = liveDotHtml(tc);
  // [v2.0.19] GRID GROUNDWORK — data-painel-id (the globally unique
  // identity the flat grid layout keys on; the local key stays).
  // [v2.1.0] the bucket class (the layout entry's `width`).
  return '<a class="home-card home-tk-card painel-w-' +
    valEsc(width || 'medium') + (tc.live ? ' is-live' : '') +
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
          '<div class="home-tk-tkline">' + liveDot + tkPillHtml(tc.ticker) +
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
  // [v2.1.15.3] the LIVE dot on the 📈 macro KPIs (the user's ask:
  // "also add to 📈 KPIs macro this green dot when it gets LIVE
  // quotes") — the same .live-dot the ranking rows and ticker cards
  // wear, on the label line, when the card's value came from the live
  // chain this refresh.
  // [v2.2.0.6] the 🔴 twin — a macro KPI the live chain never
  // answered (the SGS series: IPCA, Selic — synced data, never a
  // quote) wears the hollow red ring, so the live question answers
  // itself on EVERY card (the user's “add 🔴 to the ones that arent
  // with LIVE quotes”).
  var liveDot = k.live
    ? '<span class="live-dot" title="cotação ao vivo"></span>'
    : '<span class="live-dot is-nolive" title="Sem cotação ao vivo — dado síncrono (BCB/fechamento)"></span>';
  var h = '<div class="kpi-card painel-w-' + valEsc(width || 'small') + '"' +
    ' data-painel-key="' + esc(String(k.key != null ? k.key : '')) + '"' +
    ' data-painel-id="macro:' + esc(String(k.key != null ? k.key : '')) + '"' +
    (tip ? ' title="' + valEsc(tip) + '"' : '') + '>' +
    painelDragHandle() +
    painelResizeHandle() +
    painelHideHandle() +
    '<div class="kpi-label">' + liveDot +
      // [v2.2.0.6] the .kpi-label-txt wrap (the ellipsis contract the
      // other renderers already honor — the centralized card system)
      '<span class="kpi-label-txt">' + valEsc(k.label) + '</span>' +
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

// [v2.2.1.16] THE MACRO COMPOSITE — RETIRED (the user's call: "remove
// that monstruosity"). The 📈 KPIs macro family renders its INDIVIDUAL
// cards again (homeMacroCard — one widget per enabled KPI, the pre-
// v2.2.1.15 contract); the curated TR/juros/inflação widget the user
// asked for lives in the ⚠️ Avisos family now (homeMacroWidgetCard —
// a key of the _ALERT_CATALOG, not a macro-layout mutation).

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
      // [v2.2.2.3] U3b — THE CLUSTER ROW'S SPLIT COLUMNS (the user's
      // ask: "ticker - compra/venda - text with Registros Volume Total
      // Semana → split the last one into proper columns"): Registros
      // · Semana · Volume Total each own their own span now (the
      // payload's cluster/n_br/week_br/vol_br fields), the header row
      // above them naming the five columns.
      // [v2.2.2.3] U4/U5 — THE DATA EX CELL (the user's ask: the 📅/💰
      // proventos cards' rows carry ex_br — the paper's own ex-date
      // — beside the actionable com/paga read).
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
        var exCell = (it.ex_br && !it.cluster)
          ? '<span class="alert-ex" title="Data ex — quando o papel ficou sem ' +
            'direito">' + valEsc(it.ex_br) + '</span>' : '';
        if (it.cluster) {
          // [v2.2.2.4-fix1] the VOLUME wears the side's own color (the
          // user's ask: "make values when its compra green and when
          // its venda red") — the same val-pos/val-neg vocabulary
          // every signed read in the app wears.
          // [v2.2.2.5] a ZERO volume stays UNADORNED (the user's
          // zero-color ask on the insider tables, adapted here): the
          // payload ships the numeric vol — R$ 0,00 wears no green/red.
          var volCls = '';
          if (typeof it.vol === 'number' ? it.vol > 0
              : String(it.vol_br || '').indexOf('R$ 0,00') < 0) {
            volCls = (String(it.type_label || '') === 'compra')
              ? ' val-pos' : ' val-neg';
          }
          return '<div class="home-alert-row">' +
            '<a class="home-alert-item home-alert-cluster" href="' +
            (it.href || card.href || '/webui/carteira') + '" title="' +
            valEsc(it.ticker + ' · ' + (it.type_label || '') + ' · ' +
                   (it.value_br || '') +
                   (it.due_br ? ' · ' + it.due_br : '')) + '">' +
            '<span class="alert-tk">' + tkPillHtml(it.ticker) + '</span>' +
            '<span class="alert-type"><span class="' + tkCss + '">' +
            valEsc(it.type_label || '') + '</span></span>' +
            '<span class="alert-n">' + valEsc(it.n_br || '—') + '</span>' +
            '<span class="alert-wk" title="' + valEsc(it.due_br || '') +
              '">' +
              // [v2.2.2.6] the compact week rides week_c FIRST (the one
              // vocabulary the carteira table already owns — dd/mm/aa
              // display + the tooltip's full date; week_br stays as the
              // fallback an older payload could still ship)
              valEsc(it.week_c || it.week_br || '—') + '</span>' +
            '<span class="alert-vol' + volCls + '" title="' +
              valEsc(it.vol_br || '') + '">' +
            valEsc(it.vol_br || '—') + '</span>' +
            '</a>' +
            '</div>';
        }
        // [v2.2.2.5] THE PAYMENT-FALLBACK MARKER (deepseek 3 — the
        // review's ask): a "Data pag." cell that carries the com/ex
        // fallback (no payment date on the source) reads muted + its
        // own dotted-underline tooltip — the date alone stays on the
        // cell (the user's ask, never the "com dd/mm" words back),
        // the disclosure rides the marker, not the value.
        var dueFb = (it.due_fb ? ' alert-due-fb' : '');
        var dueTip = (it.due_fb
          ? ' title="sem data de pagamento — data com/ex"' : '');
        return '<div class="home-alert-row">' +
          '<a class="home-alert-item' + (exCell ? ' home-alert-has-ex' : '') +
          '" href="' +
          // [v2.2.2.2] the per-item href override (the insider
          // cluster rows link to their OWN company's Insiders page).
          (it.href || card.href || '/webui/carteira') + '" title="' +
          valEsc(it.ticker + ' · ' + (it.type_label || '') + ' · ' +
                 (it.value_br || '') +
                 (it.ex_br ? ' · ex ' + it.ex_br : '') +
                 (it.due_br ? ' · ' + it.due_br : '')) + '">' +
          '<span class="alert-tk">' + tkPillHtml(it.ticker) + '</span>' +
          '<span class="alert-type"><span class="' + tkCss + '">' +
          valEsc(it.type_label || '') + '</span></span>' +
          '<span class="alert-val">' + valCell + '</span>' +
          exCell +
          '<span class="alert-due' + dueFb + '"' + dueTip + '>' +
            valEsc(it.due_br || '—') + '</span>' +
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
      // [v2.2.1.13] NO PER-ENTRY ICON (the user's report: "the entries
      // have the icons infront of the info like the widget header —
      // its not needed per entrie"): the row's own flag span left —
      // the ⚠️/🌐 emoji rides the CARD's title alone, the row reads
      // code · value · due.
      return '<div class="home-alert-row">' +
        '<a class="home-alert-item" href="' +
        (it.href || card.href || '/webui/carteira') + '" title="' +
        valEsc((it.code || '') + ' · ' + (it.value_br || '') +
               (it.due_br ? ' · ' + it.due_br : '') +
               (it.bal_br ? ' · saldo ' + it.bal_br : '')) + '">' +
        '<span class="alert-code">' + valEsc(it.code || '') + '</span>' +
        '<span class="alert-val">' + vb + '</span>' +
        '<span class="alert-due">' + due + '</span>' +
        bal +
        '</a>' +
        // [v2.2.2.4-fix1] THE 🚫 DELETE BUTTON (the user's ask:
        // "add icon to delete entries from the widget") — the ⚠
        // price-alert rows carry the alert's own id (DELETE
        // /api/webui/portfolio/alerts/{id}); the 🌐 market rows carry
        // the raw rule (filtered out of painel.market_alerts on
        // identity). The button rides OUTSIDE the anchor — a nested
        // button inside the row's own link would be invalid HTML and
        // would navigate on every click.
        (card.key === 'watch' && it.aid
          ? '<button type="button" class="home-alert-del" data-del-watch="' +
            esc(String(it.aid)) + '" title="Apagar este alerta de preço"' +
            ' aria-label="Apagar o alerta ' + valEsc(it.code || '') +
            '">🚫</button>'
          : '') +
        (card.key === 'market' && it.rule
          ? '<button type="button" class="home-alert-del" data-del-rule="' +
            esc(JSON.stringify(it.rule)) +
            '" title="Apagar esta regra de mercado"' +
            ' aria-label="Apagar a regra ' + valEsc(it.code || '') +
            '">🚫</button>'
          : '') +
        '</div>';
    }).join('') + '</div>';
    // [v2.2.2.3] U3b/U4/U5 — the COLUMN HEADERS (the cards that
    // carry a cols array — the 🏢 cluster card's five columns, the
    // 📅/💰 proventos pair's Data ex column): a light label row
    // above the items.
    // [v2.2.2.4] F7/F8 — the header wears THE ROWS' OWN shape: the
    // renderer reads the rows it is labeling and picks the modifier
    // class whose CSS tracks mirror them (cluster rows → the
    // five-column cluster template · ex-carrying rows → the has-ex
    // one) — the header's labels sit on the same tracks the cells
    // below ride, on every card that carries a cols array
    var _cols = (list && list.cols) || card.cols;
    if (_cols && _cols.length) {
      var _sh = items.some(function(x) { return x && x.cluster; })
        ? ' home-alert-cols-cluster'
        : (items.some(function(x) { return x && x.ex_br && !x.cluster; })
           ? ' home-alert-cols-ex' : '');
      h = '<div class="home-alert-cols' + _sh + '">' + _cols.map(function(c) {
        // [v2.2.2.6] every label carries its own full-text title — the
        // review's P3: a narrow card can ellipsize the "Data pag." label
        // away entirely, and an ellipsized label with no tooltip left
        // the column unidentifiable (the title discloses on hover)
        return '<span title="' + valEsc(c) + '">' + valEsc(c) + '</span>';
      }).join('') + '</div>' + h;
    }
    if (list && list.extra_br) {
      h += '<div class="home-card-sub home-alert-extra">' +
        valEsc(list.extra_br) + '</div>';
    }
    return h;
  }
  return '<div class="home-alert-empty">' +
    valEsc((list && list.empty) || card.empty || '—') + '</div>';
}

// [v2.2.1.16] THE USER'S MACRO WIDGET — the ⚠️ Avisos family's own
// curated read: the twelve macro indicators the user named (TR ·
// Meta Selic · Selic mercado 12m on the first row, then the IPCA /
// IGP-M / INPC families — each its mês · 12m · ano row), in a
// purpose-built 2-column widget (the medium painel width) whose rows
// carry THREE indicators each with the smaller fonts — NOT the old
// KPI cards recycled into a box (the widget owns its own cell
// shape), and NOT a mutation of the 📈 KPIs macro family (those
// render individually, per the user's revert — both can coexist).
function homeMacroWidgetCard(card, width) {
  var rows = card.rows || [];
  var h = '<div class="home-card home-macro-widget painel-w-' +
    valEsc(width || 'medium') +
    '" data-painel-key="alert" data-painel-id="alert:macro"' +
    (card.tooltip ? ' title="' + valEsc(card.tooltip) + '"' : '') + '>' +
    painelDragHandle() +
    painelResizeHandle() +
    painelHideHandle() +
    '<div class="home-card-head"><div class="home-card-title">' +
    valEsc(card.title || '📊 Indicadores macro') + '</div>';
  if (card.subtitle) {
    h += '<div class="home-card-sub">' + valEsc(card.subtitle) + '</div>';
  }
  h += '</div><div class="home-macro-widget-body">';
  if (!rows.length) {
    h += '<div class="home-alert-empty">' +
      valEsc(card.empty || 'Sem leituras macro disponíveis.') + '</div>';
  }
  rows.forEach(function(row) {
    h += '<div class="home-macro-widget-row">';
    (row || []).forEach(function(k) {
      var tip = (k.label || '') + ': ' + (k.value || '—') +
        (k.tooltip ? ' · ' + k.tooltip : '');
      h += '<div class="home-macro-widget-cell" title="' + valEsc(tip) + '">' +
        '<span class="home-macro-widget-lbl">' + valEsc(k.label || '') +
        '</span>' +
        '<span class="home-macro-widget-val">' +
        valEsc(k.value || '—') +
        (k.delta && k.delta.text
          ? ' <span class="home-macro-widget-delta ' +
            (k.delta.dir === 1 ? 'val-pos'
              : (k.delta.dir === -1 ? 'val-neg' : 'val-zero')) + '">' +
            valEsc(String(k.delta.text)) + '</span>'
          : '') +
        '</span></div>';
    });
    h += '</div>';
  });
  return h + '</div></div>';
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
    // [v2.2.1.9] THE COMPACT FAMILY (the user's ask: "they should with
    // 1 entrie fit a 2 column, 2 line with readable info") — the ⚠️
    // Alertas de preço and 🌐 Alertas de mercado cards ride a two-line
    // row (ticker + value on the first line, the condition under it);
    // no side/bottom scrollbars on a lone entry.
    (card.compact ? ' home-alert-compact' : '') +
    // [v2.2.2.4-fix1] THE MANAGE HEAD (the user's ask: "when clicking
    // on header of this widget - open ⚙️ Configurações > 🌐 Alertas de
    // mercado / ⚠️ Alertas de preço on right side bar"): the ⚠/🌐
    // cards' OWN header opens the side panel's matching section —
    // the wiring lives in the grid boot's delegated listener
    // (50-grid-system.js), the attr names the section
    ((card.key === 'market' || card.key === 'watch')
      ? ' home-card-manage' : '') +
    ' painel-w-' + valEsc(width || 'medium') +
    '" data-painel-key="' + esc(String(card.key != null ? card.key : '')) +
    '" data-painel-id="alert:' + esc(String(card.key != null ? card.key : '')) +
    '"' + (card.tooltip ? ' title="' + valEsc(card.tooltip) + '"' : '') + '>' +
    painelDragHandle() +
    painelResizeHandle() +
    painelHideHandle() +
    '<div class="home-card-head"' +
    ((card.key === 'market' || card.key === 'watch')
      ? ' data-manage-open="' + (card.key === 'market' ? 'market' : 'alerts') +
        '" title="Abrir o ⚙️ Configurações (a aba ' +
        (card.key === 'market' ? '🌐 Alertas de mercado' : '⚠️ Alertas de preço') +
        ') — gerencie as entradas ali" tabindex="0" role="button"'
      : '') + '><div class="home-card-title">' +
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

