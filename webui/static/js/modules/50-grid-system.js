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
    // [v2.1.15.5] the ⭐ account card — the ranking's own band.
    (e && e.section === 'star') ? 4.5 :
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
  // [v2.2.1.16] THE COMPOSITE'S CHILD-SKIP — RETIRED WITH THE
  // COMPOSITE: every macro entry is a real, visible card again and
  // packs on its own box (no client-only _mc flag exists anywhere —
  // the pre-v2.2.1.15 packer contract, restored).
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

// [v2.2.1.16] openai 6 — ONE CLEANER OWNS EVERY LAYOUT PUT: the drag
// commit, putLayout and the ✕ hide path all ride the same door (the
// hide path used to ship `window._homeData.layout` straight — whatever
// the render loop had written onto the live entries rode the PUT; the
// server's validator rebuilds the fixed field set anyway, but the
// claim "every save path ships a clean layout" is true only when ONE
// shared door normalizes). [v2.2.1.16] the composite's client-only
// flags retired with the monster — the cleaner stays as the one door:
// a shallow copy per entry, the canonical place a future client-only
// key strips. Paste/undo build their entries through parseLayoutJson's
// fixed key set and reset PUTs [] — already clean by construction.
function cleanPainelLayout(layout) {
  return (layout || []).map(function(e) {
    if (!e) return e;
    return Object.assign({}, e);
  });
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
  // [v2.2.1.16] the PUT body rides the shared cleaner (openai 6's one
  // door — every layout PUT normalizes through cleanPainelLayout; the
  // composite's client-only flags retired with the monster, so the
  // cleaner's job today is the normalization itself).
  var body = cleanPainelLayout(layout);
  fetch('/api/webui/settings', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    // [v2.1.2] mistral L-O5 — the legacy slices ride the drag commit's
    // own PUT (derived from the flat order's section prefixes): a user
    // who arranges EXCLUSIVELY by dragging leaves the seed fresh too —
    // delete painel.layout = reset to what you SEE, never to a
    // months-old order.
    body: JSON.stringify({
      'painel.layout': body,
      'home.kpis': body.filter(function(e) {
        return e.id.indexOf('macro:') === 0;
      }).map(function(e) { return e.id.slice(6); }),
      'home.ticker_kpis': body.filter(function(e) {
        return e.id.indexOf('ticker:') === 0;
      }).map(function(e) { return e.id.slice(7); }),
      'home.cards': body.filter(function(e) {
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
  // [v2.2.1.17] U4 — THE LOST-UPDATE RACE + THE FEEDBACK (the user's
  // reports: "to hide widgets is taking longer", "after hidding
  // multiples, grid restores to previous point"): the OLD flow read
  // window._homeData.layout at click time — but the payload only
  // refreshes after the hide's own refetch, so the SECOND ✕ read the
  // PRE-first-hide list and its PUT WROTE THE FIRST CARD BACK (the
  // resurrected grid); every ✕ also paid its own FULL home payload
  // walk. The new contract: (1) the in-memory layout updates AT
  // CLICK TIME so the next hide builds on the kept list; (2) the card
  // leaves the DOM at once (instant feedback, no waiting on the
  // refetch); (3) the PUTs ride ONE serialized chain (no interleaved
  // saves); (4) the refetch is DEBOUNCED — N hides in a burst pay
  // ONE payload walk when the burst settles, not N.
  var _hideChain = Promise.resolve();
  var _hideRefetchT = null;
  function _hideScheduleRefetch() {
    if (_hideRefetchT) clearTimeout(_hideRefetchT);
    _hideRefetchT = setTimeout(function() {
      _hideRefetchT = null;
      _homeReq = null;                 // the memo busts — the walk runs
      loadHomeData();                  // the grid re-packs on the kept list
    }, 700);
  }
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
    var kept = cleanPainelLayout(
      layout.filter(function(x) { return x && x.id !== id; }));
    // [v2.1.5 · F3] the pre-hide arrangement rides the one-level undo
    // stack (the ✕ is a layout save too).
    window.__pnlPushUndo(layout);
    // [v2.2.1.17] U4 — the local state moves NOW (the next ✕ reads
    // the already-hidden list — its PUT can never resurrect this
    // card), and the card leaves the DOM at once.
    window._homeData.layout = kept;
    if (card && card.parentNode) card.parentNode.removeChild(card);
    _hideChain = _hideChain.then(function() {
      return fetch('/api/webui/settings', {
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
      }).then(function(r) { return r.json(); });
    }).then(function(j) {
      if (j && j.ok) {
        painelOrderMsg('✅ Widget oculto — volta pelo ⚙️ Gerenciar Painel');
      } else {
        painelOrderMsg('⚠️ Não foi possível ocultar o widget');
      }
      _hideScheduleRefetch();
    }).catch(function() {
      painelOrderMsg('⚠️ Erro de rede ao ocultar o widget');
      _hideScheduleRefetch();     // the refetch restores what failed
    });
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
  // [v2.2.2.4-fix1] THE 🚫 DELETE + THE MANAGE HEAD — the same
  // delegated pattern the tab switch owns: one body listener that
  // survives every re-render the grid paints.
  //   • .home-alert-del[data-del-watch] — the ⚠ price-alert rows:
  //   DELETE /api/webui/portfolio/alerts/{id}; on ok the row leaves
  //   the DOM AND window._homeData (a tab flip never resurrects it).
  //   • .home-alert-del[data-del-rule] — the 🌐 market rows: the
  //   rules live in settings (painel.market_alerts) with no id — the
  //   read filters the matching rule out by identity and PUTs the
  //   rest back (the same GET→filter→PUT chain the settings editor
  //   itself rides).
  //   [v2.2.2.5] THE REVIEW'S TWO HARD GUARDS (openai P2 ×2):
  //   (a) a FAILED settings GET can never wipe the rules — the old
  //   path read the error body as an empty list and PUT it back,
  //   clearing painel.market_alerts; the GET must be .ok and the
  //   list an Array, or the delete aborts (the button re-enables).
  //   (b) ONE 🚫 removes ONE occurrence — identical duplicate rules
  //   all matched the old identity filter and vanished together; the
  //   filter now drops only the FIRST matching occurrence.
  //   • .home-card-head[data-manage-open] — the ⚠/🌐 cards' head
  //   opens the side panel's matching section (the user's ask).
  document.body.addEventListener('click', function(e) {
    var t = e.target && e.target.closest ? e.target : null;
    var del = t && t.closest ? t.closest('.home-alert-del') : null;
    if (del && !del.disabled) {
      e.preventDefault();
      e.stopPropagation();
      var row = del.closest('.home-alert-row');
      var cardEl = del.closest('[data-painel-id]');
      var cardKey = cardEl
        ? String(cardEl.getAttribute('data-painel-id') || '').split(':')[1]
        : '';
      del.disabled = true;
      var _done = function() {
        // remove the row from the DOM + from the in-memory card (a
        // tab re-render never resurrectes a deleted entry); an emptied
        // card re-renders its own honest empty state.
        // [v2.2.2.5] the in-memory purge drops ONE occurrence too
        // (the settings PUT above kept the identical twin — the
        // in-memory twin vanishing until the next payload refresh
        // was the same duplicate-wipe class the review flagged)
        var _dropOne = function(list) {
          var gone = false;
          return (list || []).filter(function(x) {
            if (!gone && (x === _gone || _sameDel(x, _gone))) {
              gone = true;
              return false;
            }
            return true;
          });
        };
        if (row) row.remove();
        ((window._homeData && window._homeData.alert_cards) || [])
          .forEach(function(c) {
            if (!c || c.key !== cardKey) return;
            (c.tabs || []).forEach(function(tb) {
              if (tb && tb.items) tb.items = _dropOne(tb.items);
            });
            if (c.items) c.items = _dropOne(c.items);
            if (!(c.items || []).length && !(c.tabs || []).length) {
              var body = cardEl && cardEl.querySelector('.home-alert-body');
              if (body) body.innerHTML =
                '<div class="home-alert-empty">' +
                valEsc(c.empty || 'Nenhuma entrada.') + '</div>';
            }
          });
      };
      var _gone = null;
      var _sameDel = function(x, gone) { return false; };
      if (del.getAttribute('data-del-watch')) {
        var aid = String(del.getAttribute('data-del-watch') || '');
        _gone = { aid: aid };
        _sameDel = function(x, gone) {
          return !!x && String(x.aid || '') === String(gone.aid);
        };
        fetch('/api/webui/portfolio/alerts/' + encodeURIComponent(aid), {
          method: 'DELETE'
        })
          .then(function(r) { return r.json().catch(function() { return {}; }); })
          .then(function(j) {
            if (j && j.ok) { _done(); }
            else { del.disabled = false; }
          })
          .catch(function() { del.disabled = false; });
      } else if (del.getAttribute('data-del-rule')) {
        var rule = null;
        try { rule = JSON.parse(del.getAttribute('data-del-rule') || '{}'); }
        catch (err) { rule = null; }
        if (!rule) { del.disabled = false; return; }
        _gone = rule;
        _sameDel = function(x, gone) {
          if (!x || !x.rule) return false;
          return (String(x.rule.metric || '') === String(gone.metric || '')) &&
                 (String(x.rule.op || '') === String(gone.op || '')) &&
                 (String(x.rule.value) === String(gone.value)) &&
                 (String(x.rule.label || '') === String(gone.label || ''));
        };
        fetch('/api/webui/settings')
          .then(function(r) {
            // [v2.2.2.5] the GET must BE .ok — an error body parsed
            // as an empty list would PUT the wipe (the review's
            // failed-read-deletes-everything finding)
            if (!r.ok) { throw new Error('settings read failed'); }
            return r.json();
          })
          .then(function(j) {
            var cur = ((j && j.values) || {})[
              'painel.market_alerts'] || [];
            if (!Array.isArray(cur) || !cur.length) {
              // nothing to remove (or the payload is not a list) — a
              // failed/unexpected read never reaches the PUT
              throw new Error('no market rules to remove');
            }
            // [v2.2.2.5] ONE occurrence: the first identical match
            // drops, an identical twin stays (the review's duplicate
            // wipe finding)
            var dropped = false;
            var kept = cur.filter(function(r2) {
              if (!dropped &&
                  (String((r2 && r2.metric) || '') === String(rule.metric || '')) &&
                  (String((r2 && r2.op) || '') === String(rule.op || '')) &&
                  (String((r2 && r2.value)) === String(rule.value)) &&
                  (String((r2 && r2.label) || '') === String(rule.label || ''))) {
                dropped = true;
                return false;
              }
              return true;
            });
            if (!dropped) { throw new Error('rule already gone'); }
            return fetch('/api/webui/settings', {
              method: 'PUT',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ 'painel.market_alerts': kept })
            });
          })
          .then(function(r) {
            if (r && r.ok) {
              window.__settingsRev = (window.__settingsRev || 0) + 1;
              document.dispatchEvent(
                new CustomEvent('webui:settings-saved'));
              _done();
            } else { del.disabled = false; }
          })
          .catch(function() { del.disabled = false; });
      }
      return;
    }
    var head = t && t.closest
      ? t.closest('.home-card-head[data-manage-open]') : null;
    if (head) {
      e.preventDefault();
      var sec = String(head.getAttribute('data-manage-open') || '');
      if (sec && typeof window.__spOpen === 'function') {
        window.__spOpen(sec);
      }
    }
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

// ═══ [v2.2.0.7] PAGE GRIDS — every page gets its own KPI grid ═══════════
//
// THE v2.2.0.7 REWORK (the user's reports + openai U1–U7): the round's
// own review caught the core bug — the packer's zero-based coordinates
// were written STRAIGHT as CSS Grid line numbers, and line 0 is
// invalid: every card fell back to auto-placement in a single 38px
// track (the "all had height 0.5" report), the drag/resize math read
// positions that never matched the rendered layout, and the whole
// engine felt nothing like the Painel. This rewrite fixes:
//
//   U1  zero-based pack coords → +1 at EVERY CSS line write (the
//       packer stays 0-based internally; the RENDER boundary converts)
//   U2  the manager's visibility checkbox reads `!e.hidden` (a hidden
//       card kept a layout entry, so `!!e` marked it checked — the
//       restore path was dead)
//   U3  the load gate: mutations before the settings GET resolves (or
//       after it FAILED) queue in _pending — a partial map can never
//       overwrite the saved layouts of other pages
//   U4  the resize row pitch counts the GAP (38+16, read from the
//       computed style — the old 38-only math made every half-step
//       feel wrong)
//   U5  a ResizeObserver per grid: the column count recalculates when
//       the container changes width (the browser, the 648px side panel)
//   U6  a view that re-registers (a pane re-rendered in place) gets
//       its grid INVALIDATED + reapplied (the observer now sees
//       .pg-item additions too, not just whole .pg-grid nodes)
//   +   THE LIVE DRAG PREVIEW — the Painel's own feel: dragover places
//       the card at the pointer cell (evict-and-flow), the grid
//       repaints live under the pointer; drop commits, a cancel
//       (dragend without drop) restores the snapshot
//   +   the ✏️ icon editor is GONE (the user's ask — the tabs read the
//       painel.icons vocabulary, no in-place editing)
//
// THE v2.2.0.9 RACE ROUND (G2/G3/G4 + the manager staleness):
//   G2  the pre-load mutations carry a DIRTY SET — only the cards the
//       caller TOUCHED win the load merge (the pending list holds
//       every card, so one pre-load edit used to flatten the whole
//       saved view back to defaults)
//   G3  gesture EXCLUSIVITY — every gesture owns a gid; drag/resize
//       cancel each other at start, a commit/cancel answers only its
//       own _live preview (they shared one unowned slot before)
//   G4  saves SERIALIZE on a chain behind a generation fence; the
//       ♻️ reset (resetLayouts) bumps the generation and rides the
//       same chain, so an older save can never complete after it
//   G6  the manager's re-open refresh (setSection) + the signature
//       recording (managerSig) — the 🧩 body never keeps the LAST
//       page's views again; the manager retry no longer calls a DOM
//       node as its callback
//
var PageGrids = (function() {
  var _layouts = null;        // null = the settings GET still in flight
  var _loadFailed = false;     // the GET failed — mutations queue, nothing saves
  var _pending = {};           // view → entries (pre-load mutations, merged per-CARD on load)
  var _dirty = {};             // [v2.2.0.9] G2 — key → {cardId: true} (the pre-load
                               // DIRTY set; null = whole-view replace). The pending
                               // list is default-derived, so the load merge only
                               // trusts the cards the caller TOUCHED — every
                               // untouched card keeps its saved placement.
  var _live = null;            // [v2.2.0.8] {key, entries} — the in-flight gesture's
                               // preview (dragover/pointermove). NEVER written into
                               // _layouts directly (U1: a null _layouts used to
                               // throw on dragover and strand the gesture).
                               // [v2.2.0.9] G3 — carries the gesture's gid: a
                               // commit/cancel only answers its OWN gesture.
  var _views = {};            // key → {cards: [{id,label,html?}], page}
  var _pageKeys = [];         // views seen (registration order)
  var _mo = null;
  var _saveT = null;
  // [v2.2.0.9] G4 — saves SERIALIZE on a chain behind a generation
  // fence: the old fire-and-forget PUT could land AFTER the reset's
  // PUT and write the old layouts back over it (the reset raced its
  // own tail). Every queued save snapshots its body + generation; a
  // generation bump kills the stragglers.
  var _saveGen = 0;
  var _saveChain = Promise.resolve();
  // [v2.2.0.10] G4 — THE SETTINGS LOAD FENCE: loads carry their own
  // request generation, so a pre-reset GET that resolves AFTER the
  // reset's own refresh can never publish the pre-reset layouts over
  // the fresh state (the openai review's "old GET completes after the
  // reset GET" race). `_loadGen` bumps on every loadSettings START and
  // on the reset's cancelPendingSave; only the newest generation may
  // write `_layouts`.
  var _loadGen = 0;
  // [v2.2.0.10] G4 — THE RESET STATE: "resetting" = the authoritative
  // reset PUT is in flight — mutations queue in _pending and SAVES ARE
  // REFUSED until the reset's own refresh GET lands (the openai
  // review: a mutation between the reset's PUT and its GET wrote the
  // OLD `_layouts` snapshot back, resurrecting the reset layouts).
  var _resetting = false;

  var ROW_H = 38, GAP = 16;   // the pitch (re-read per grid from computed style)

  function slug(s) {
    return String(s || '').toLowerCase().normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 48)
      || 'kpi';
  }

  function spanFor(e, cols) {
    if (e.width === 'full') return Math.max(1, cols);
    if (e.width === 'medium') return Math.min(2, cols);
    if (e.width === 'large') return Math.min(3, cols);
    if (e.width === 'small') return 1;
    var n = parseInt(e.width, 10);
    if (isFinite(n) && n >= 1) return Math.min(n, cols);
    return 1;
  }
  function tracksFor(e) {
    var h = parseFloat(e.height);
    if (!isFinite(h) || h < 1) h = 1;
    return Math.max(2, Math.round(Math.min(9, h) * 2));
  }

  // The generic packer (0-based rows/cols; the RENDER boundary adds the
  // +1 CSS lines need): pass 1 honors saved row/col when free; pass 2
  // flows the rest first-fit row-major.
  function pack(entries, cols) {
    var occ = {};
    function _free(r, c, span, rs) {
      if (c + span > cols) return false;
      for (var i = 0; i < rs; i++)
        for (var j = 0; j < span; j++)
          if (occ[(r + i) + ',' + (c + j)]) return false;
      return true;
    }
    var out = [];
    entries.forEach(function(e) { e._placed = false; });
    entries.forEach(function(e) {
      if (e.row == null || e.col == null || e.row < 0 || e.col < 0) return;
      var span = spanFor(e, cols), rs = tracksFor(e);
      if (!_free(e.row, e.col, span, rs)) return;
      for (var i = 0; i < rs; i++)
        for (var j = 0; j < span; j++)
          occ[(e.row + i) + ',' + (e.col + j)] = true;
      out.push({ id: e.id, row: e.row, col: e.col, span: span, rspan: rs });
      e._placed = true;
    });
    var r = 0, c = 0;
    entries.forEach(function(e) {
      if (e._placed) return;
      var span = spanFor(e, cols), rs = tracksFor(e);
      for (;;) {
        if (c + span > cols) { c = 0; r++; continue; }
        if (_free(r, c, span, rs)) break;
        c++;
      }
      for (var i = 0; i < rs; i++)
        for (var j = 0; j < span; j++)
          occ[(r + i) + ',' + (c + j)] = true;
      out.push({ id: e.id, row: r, col: c, span: span, rspan: rs });
      e._placed = true;
    });
    return out;
  }

  // [v2.2.1.15] U5 — THE PLACEMENT WRITEBACK (the KPI grid's own
  // position-save bug, caught live on the macro overview): the
  // packer's placements (pass-1 keeps AND pass-2 flows) lived only
  // in the DOM — a commit wrote the raw entries whose UNTOUCHED
  // cards carried no coordinates, so they saved as "never placed"
  // (the −1 sentinel) and the next pack re-flowed them around the
  // moved card: the neighbors slid right and the arrangement the
  // user built never stuck (every reload re-told a different story).
  // The commit now writes the packer's OWN placement back into every
  // entry: what the screen shows is what persists, and pass-1 keeps
  // every card where it visually sits.
  function packInto(entries, cols) {
    var visible = entries.filter(function(e) { return !e.hidden; });
    var placed = pack(visible, cols);
    var by = {};
    placed.forEach(function(p) { by[p.id] = p; });
    entries.forEach(function(e) {
      var p = by[e.id];
      if (p) { e.row = p.row; e.col = p.col; }
    });
    return entries;
  }

  // A view's entries: the LIVE gesture preview (dragover/resize — a
  // copy, never the saved objects), else saved (ids still alive,
  // `hidden` preserved) + never-seen cards appended visible with their
  // default bucket. [v2.2.0.8] U2 — before the settings GET lands the
  // PENDING map answers (a pre-load hide/resize/move reads its own
  // edit, not the defaults), and the load MERGES per-card (below).
  function entriesFor(key, cards) {
    if (_live && _live.key === key) return _live.entries;
    // [v2.2.0.10] G4 — during an authoritative reset the PENDING map
    // answers (mutations park there while the reset PUT is in flight),
    // never the transient empty `_layouts`.
    var saved = (((_resetting ? _pending : (_layouts || _pending))[key]) || []);
    var alive = {};
    cards.forEach(function(c) { alive[c.id] = true; });
    var out = saved.filter(function(e) { return alive[e.id]; });
    var seen = {};
    out.forEach(function(e) { seen[e.id] = true; });
    cards.forEach(function(c) {
      if (!seen[c.id]) out.push({ id: c.id,
                                  width: c.defWidth || 'small',
                                  height: c.defHeight || 1 });
    });
    return out;
  }

  // ── the card DOM ─────────────────────────────────────────────────────
  function dragHandle() {
    return '<span class="painel-drag" draggable="true" ' +
      'title="⠿ Arraste para mover no grid" aria-hidden="true">⠿</span>';
  }
  function resizeHandle() {
    return '<span class="painel-resize" ' +
      'title="◢ Arraste para redimensionar o card" aria-hidden="true">◢</span>';
  }
  function hideHandle() {
    return '<span class="painel-hide" ' +
      'title="Ocultar card — volta pelo 🔧 Gerenciar Grid" aria-hidden="true">✕</span>';
  }

  // One .pg-item: a RICH card (the caller's own HTML — the carteira
  // user/account cards) or a KPI cell (label + value/chip/delta/tone).
  function cardHtml(key, reg, k) {
    var h = '<div class="pg-item' + (reg.html ? ' pg-rich' : ' kpi-card') +
      '" data-pg-key="' + esc(key) + '" data-pg-id="' + esc(reg.id) + '">';
    h += dragHandle() + resizeHandle() + hideHandle();
    if (reg.html) {
      return h + reg.html + '</div>';
    }
    var tip = k.tooltip || '';
    var val = k.raw ? String(k.value || '')
                    : valChipHtml(k.chip, k.value);
    if (k.tone) {
      var tc = k.tone === 'pos' ? 'val-pos'
             : (k.tone === 'neg' ? 'val-neg' : 'val-zero');
      val = '<span class="' + tc + '">' + val + '</span>';
    }
    // [v2.2.0.8] THE ONE-LINE LABEL — the ⓘ rides AFTER the label
    // text on the SAME line (the house style every other KPI renderer
    // owns — "Ações Totais ⓘ"); the v2.2.0.6 take put a standalone
    // tip span BEFORE the .kpi-label block, so the label wrapped to
    // its own line and read "Ⓧ / Ações Totais" (the user's report).
    h += '<div class="kpi-label"><span class="kpi-label-txt">' +
        valEsc(k.label) + '</span>' +
        (tip ? ' <span class="val-info" title="' + valEsc(tip) +
           '">ⓘ</span>' : '') + '</div>' +
      '<div class="kpi-value">' + val +
        (k.delta && k.delta.text
          ? ' <span class="kpi-delta ' +
            (k.delta.dir === 1 ? 'val-pos'
              : (k.delta.dir === -1 ? 'val-neg' : 'val-zero')) + '" ' +
            'title="vs mês anterior">' + valEsc(String(k.delta.text)) + '</span>'
          : '') +
      '</div></div>';
    return h;
  }

  // The public renderer — the drop-in for valKpisHtml (KPI cells) and
  // the rich-card door (the carteira users/accounts walls). Cards may
  // carry {id?, label, html, width?, height?} — html = the caller's
  // own card body; width/height = the DEFAULT bucket (the rich cards
  // default to the 📊 ticker size: 2 cols × 3 rows).
  function kpis(key, cards) {
    var list = (cards || []).filter(function(c) {
      return c && (c.label || c.html);
    });
    var reg = [], used = {};
    list.forEach(function(c) {
      var id = c.id ? String(c.id) : slug(c.label);
      while (used[id]) id = id + '-x';
      used[id] = true;
      reg.push({ id: id, label: c.label || (c.id || ''),
                 html: c.html || null,
                 defWidth: c.width || 'small',
                 defHeight: c.height || 1 });
    });
    if (_pageKeys.indexOf(key) < 0) _pageKeys.push(key);
    _views[key] = { cards: reg, page: pageTag() };
    var h = '<div class="pg-grid" data-pg-key="' + esc(key) + '">';
    list.forEach(function(k, i) { h += cardHtml(key, reg[i], k); });
    return h + '</div>';
  }

  // ── apply: cols, pack, the +1 CSS line writes, hide, observe ──────
  function pitchOf(grid) {
    try {
      var cs = getComputedStyle(grid);
      var g = parseFloat(cs.columnGap);
      if (isFinite(g)) { GAP = g; }
    } catch (err) { /* the fallbacks stand */ }
    return ROW_H + GAP;
  }
  function colsOf(grid, w) {
    var gap = GAP;
    var width = w != null ? w : (grid.clientWidth || 600);
    // [v2.2.0.8] THE SHARED KPI COLUMN SYSTEM — the SAME math the
    // Painel's syncHomeGrids owns (K = how many 300px ticker cards
    // fit → cols = 2K): a PageGrids span-1 cell is EXACTLY one 📈
    // KPIs macro cell and a span-2 card exactly one 📊 ticker card.
    // The v2.2.0.6/0.7 take used a 200px floor (half the columns),
    // so a configured col-1 card rendered as wide as the macro
    // grid's col-2 and the user could never make a card narrower
    // (the report: "renders 2 cols while the config says col 1").
    var K = Math.max(1, Math.floor((width + gap) / (300 + gap)));
    return Math.min(16, Math.max(2, 2 * K));
  }
  function applyGrid(grid) {
    if (!grid) return;
    var key = grid.getAttribute('data-pg-key');
    var cards = (_views[key] || {}).cards || [];
    if (!cards.length) return;
    var pitch = pitchOf(grid);
    var cols = colsOf(grid);
    var prevCols = grid._pgCols;
    grid._pgCols = cols;
    grid.style.setProperty('--pg-cols', String(cols));
    var entries = entriesFor(key, cards);
    var visible = entries.filter(function(e) { return !e.hidden; });
    var placed = pack(visible, cols);
    var byPos = {};
    placed.forEach(function(p) { byPos[p.id] = p; });
    var hiddenIds = {};
    entries.forEach(function(e) {
      if (e.hidden) hiddenIds[e.id] = true;
    });
    Array.prototype.forEach.call(grid.querySelectorAll('.pg-item'),
      function(el) {
        var id = el.getAttribute('data-pg-id');
        if (hiddenIds[id]) { el.style.display = 'none'; return; }
        var p = byPos[id];
        if (!p) { el.style.display = 'none'; return; }
        el.style.display = '';
        // U1 — CSS Grid lines are ONE-based; the packer is zero-based
        el.style.gridRow = (p.row + 1) + ' / span ' + p.rspan;
        el.style.gridColumn = (p.col + 1) + ' / span ' + p.span;
      });
    grid._pgApplied = true;
    // U5 — the column count recalculates when the container changes
    // (the browser resize, the 648px side panel opening)
    if (grid._pgRO || typeof ResizeObserver === 'undefined') return;
    grid._pgRO = new ResizeObserver(function() {
      if (grid._pgRaf) return;
      grid._pgRaf = requestAnimationFrame(function() {
        grid._pgRaf = 0;
        if (colsOf(grid) !== grid._pgCols) applyGrid(grid);
      });
    });
    grid._pgRO.observe(grid);
  }

  // U6 — a re-rendered pane invalidates its grid explicitly
  function invalidate(key) {
    Array.prototype.forEach.call(
      document.querySelectorAll('.pg-grid[data-pg-key="' + key + '"]'),
      function(g) { g._pgApplied = false; applyGrid(g); });
  }

  // ── the observer: .pg-grid AND .pg-item additions, rAF-batched ──
  function sweep(muts) {
    var pend = [];
    (muts || []).forEach(function(m) {
      Array.prototype.forEach.call(m.addedNodes || [], function(n) {
        if (!n.querySelectorAll) return;
        if (n.classList && n.classList.contains('pg-grid')) pend.push(n);
        if (n.classList && n.classList.contains('pg-item')) {
          var g = n.closest ? n.closest('.pg-grid') : null;
          if (g) { g._pgApplied = false; pend.push(g); }
        }
        Array.prototype.forEach.call(
          n.querySelectorAll('.pg-grid, .pg-item'), function(el) {
            if (el.classList.contains('pg-grid')) pend.push(el);
            else {
              var g = el.closest('.pg-grid');
              if (g) { g._pgApplied = false; pend.push(g); }
            }
          });
      });
    });
    // dedupe + apply (applyGrid is idempotent; hidden panes get their
    // cols recomputed when they become visible via the ResizeObserver).
    // [v2.2.0.8] U4 — dedupe by DOM NODE, not view key: two live grids
    // CAN share a key (the same view rendered in two panes — the
    // company subtabs share pane keys by design), and the old
    // seen-by-key skip left the second grid unapplied (no placement,
    // no ResizeObserver).
    var seenNodes = [];
    pend.forEach(function(g) {
      if (seenNodes.indexOf(g) >= 0) return;
      seenNodes.push(g);
      applyGrid(g);
    });
    refreshManager();
  }

  // ── persistence — the U3 load gate ─────────────────────────────────
  function saveNow() {
    _saveT = null;
    // [v2.2.0.11] G4 — THE RE-ARM DURING A RESET (the deepseek review:
    // a save whose timer fires while `_resetting` is up used to die
    // silently — the queued mutations lived in _pending but never
    // persisted if no further edit re-armed the timer). The reset's
    // own refresh GET (or its catch) always clears `_resetting`, so a
    // bounded re-arm keeps the pending save alive until the store is
    // authoritative again — never an infinite spin (a reset that
    // never settles leaves the parked edits un-saved exactly as
    // before, after `_resetRearms` gives up).
    if (_resetting) {
      if (_resetRearms < 25) {   // ~10s at the 400ms cadence
        _resetRearms++;
        _saveT = setTimeout(saveNow, 400);
      }
      return;
    }
    if (_layouts == null || _loadFailed) return;   // never a partial overwrite
    // [v2.2.0.9] G4 — the body is a SNAPSHOT built at QUEUE time (a
    // later _layouts must never ride this write — building it inside
    // the .then would ship whatever _layouts holds by THEN, not by
    // now), and the write rides the CHAIN, so two quick edits land
    // in order. The generation fence drops any save queued before an
    // authoritative reset — an older save can never complete after it.
    var gen = _saveGen;
    var body = JSON.stringify({ 'page.grids': _layouts });
    _saveChain = _saveChain.then(function() {
      if (gen !== _saveGen) return;
      return fetch('/api/webui/settings', {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: body
      }).then(function(r) {
        // [v2.2.0.10] G4 — an HTTP failure is NOT a silent success
        // (the openai review: a PUT answering HTTP 500 resolved the
        // promise, so the lost save was neither reported nor
        // retried while the chain marched on). Non-ok: warn once and
        // re-arm ONE bounded retry (a fresh user edit resets the
        // counter through scheduleSave) — three straight losses stop
        // trying so a down server never loops forever.
        if (!r.ok) {
          if (typeof console !== 'undefined' && console.warn)
            console.warn('[grids] layout save failed: HTTP ' + r.status);
          if (_saveFails < 3) {
            _saveFails++;
            if (!_saveT) _saveT = setTimeout(saveNow, 1500);
          }
        } else {
          _saveFails = 0;
        }
        return r;
      });
    }).catch(function() { /* the next mutation re-saves */ });
  }
  // [v2.2.0.10] G4 — the failed-save counter (see saveNow): bounded
  // retries, reset by every successful write and every fresh edit.
  var _saveFails = 0;
  // [v2.2.0.11] G4 — the reset-parked save's own re-arm counter (see
  // saveNow's resetting branch).
  var _resetRearms = 0;
  function scheduleSave() {
    if (_saveT) clearTimeout(_saveT);
    _resetRearms = 0;   // a fresh edit owns a fresh re-arm budget
    _saveT = setTimeout(saveNow, 400);
  }
  // [v2.2.0.9] G2 — setEntries(key, entries, dirtyIds, whole): the
  // pre-load branch now records WHICH cards the caller touched. The
  // old take queued the whole default-derived list with no annotation,
  // so the load merge overwrote every UNTOUCHED card's saved placement
  // with its default the moment any one card was edited before the
  // settings GET landed. `whole` = a whole-view replace (the manager's
  // per-view ♻️ reset); a `null` dirty record = the merge's own
  // whole-replace case (below).
  // [v2.2.0.10] G2 — THE NULL SENTINEL SURVIVES (the openai review):
  // the old accumulate `var d = _dirty[key] || (_dirty[key] = {})`
  // treated the whole-view `null` as absence and overwrote it with a
  // {} — a dirty-card edit after a pre-load ♻️ reset silently demoted
  // the whole-view replacement to a per-card merge, resurrecting the
  // very saved placements the reset meant to drop. A pending
  // whole-replace DOMINATES: the pending list carries every card, so
  // a later card edit rides it and the sentinel stays null.
  // [v2.2.1.16] openai 3 — THE LIVE GRID FOR A VIEW: the initiating
  // grid first (it was interactive — visible by construction), else
  // the first VISIBLE grid carrying the key. A querySelector's first
  // match can be a HIDDEN pane (two live grids CAN share a key — the
  // company subtabs do), and a hidden pane's clientWidth folds to the
  // 600px fallback (2 cols) — packing a 6-col arrangement against it
  // would write garbage placements. Only when nothing is visible does
  // the first match answer (its last-applied count — the pre-2.1.16
  // behavior, the best available guess).
  function _pgGridFor(key, grid) {
    if (grid && grid.clientWidth) return grid;
    var all = document.querySelectorAll(
      '.pg-grid[data-pg-key="' + key + '"]');
    var best = null;
    Array.prototype.forEach.call(all, function(g) {
      if (!best && g.clientWidth) best = g;
    });
    return best || (all.length ? all[0] : null) || grid || null;
  }
  // [v2.2.1.16] openai 3 — THE COMMIT-TIME COLUMN COUNT: colsOf(grid)
  // reads the live container's own width SYNCHRONOUSLY — the cached
  // _pgCols can be stale for a whole rAF window (a container resize —
  // the side panel opening/closing — commits between the width change
  // and the ResizeObserver's callback, packing against the PREVIOUS
  // count). The cache answers only for a hidden grid (no live width).
  function _pgColsFor(grid) {
    if (!grid) return 6;
    if (grid.clientWidth) return colsOf(grid);
    return grid._pgCols || 6;
  }
  function setEntries(key, entries, dirtyIds, whole, grid) {
    if (_layouts == null || _resetting) {
      _pending[key] = entries;
      if (whole || _dirty[key] === null) {
        _dirty[key] = null;
      } else if (dirtyIds && dirtyIds.length) {
        var d = _dirty[key] || (_dirty[key] = {});
        dirtyIds.forEach(function(id) { d[id] = true; });
      }
      return;
    }
    // [v2.2.1.15] U5 — the placement writeback rides EVERY commit
    // (drop · resize · hide · the manager's edits): the live grid's
    // own column count packs the arrangement ONCE and the placements
    // persist into the saved entries — never the raw "never placed"
    // coordinates that re-flowed the neighbors on the next visit.
    // [v2.2.1.16] openai 3 — the packer reads the INITIATING grid (the
    // callers pass it: a drag/resize/hide owns its own grid) and the
    // LIVE width at commit time — never the first querySelector match
    // (a hidden pane's 2-col fallback) and never a stale cached count.
    var g = _pgGridFor(key, grid);
    if (g) packInto(entries, _pgColsFor(g));
    _layouts[key] = entries;
    scheduleSave();
  }
  function loadedMap(j) {
    var v = j && (j.values ? j.values['page.grids'] : j['page.grids']);
    return (v && typeof v === 'object' && !Array.isArray(v)) ? v : {};
  }

  // ── the gestures (document-delegated, one set per process) ────────
  var _drag = null, _rs = null;
  // [v2.2.0.9] G3 — gesture EXCLUSIVITY: the drag and the resize used
  // to share ONE unowned _live slot, so a drop could commit the OTHER
  // gesture's preview (it checked only _live.key). Every gesture now
  // carries a gid; a preview/commit/cancel answers only its OWN.
  var _gestSeq = 0;
  var _cancelGestures = null;   // armed inside initGestures (below)
  function gridOf(el) {
    return el && el.closest ? el.closest('.pg-grid') : null;
  }
  function cellAt(grid, clientX, clientY) {
    var cols = grid._pgCols || 6;
    var rect = grid.getBoundingClientRect();
    var cellW = (rect.width + GAP) / cols;
    var pitch = ROW_H + GAP;
    var col = Math.floor((clientX - rect.left) / cellW);
    var row = Math.floor((clientY - rect.top) / pitch);
    return { row: Math.max(0, row), col: Math.max(0, Math.min(cols - 1, col)) };
  }
  function snapshotOf(entries) {
    return entries.map(function(e) {
      return { id: e.id, row: e.row, col: e.col, width: e.width,
               height: e.height, hidden: !!e.hidden };
    });
  }
  function initGestures() {
    document.addEventListener('dragstart', function(e) {
      var grip = e.target && e.target.closest
        ? e.target.closest('.pg-grid .painel-drag') : null;
      if (!grip) return;
      var item = grip.closest('.pg-item'), grid = gridOf(item);
      if (!item || !grid) return;
      e.dataTransfer.effectAllowed = 'move';
      try { e.dataTransfer.setData('text/plain', 'pg'); } catch (err) {}
      var key = grid.getAttribute('data-pg-key');
      // [v2.2.0.9] G3 — a drag STARTING cancels an active RESIZE first
      // (and vice versa below): with one shared _live slot the drag's
      // snapshot could capture the resize's mid-air preview, and the
      // drop then committed a placement nobody made.
      if (_rs) _rsEnd(true);
      var cards = (_views[key] || {}).cards || [];
      var snapshot = snapshotOf(entriesFor(key, cards));
      // [v2.2.0.8] U3 — the drag's row clamp: at most ONE row past the
      // current bottom (the old document-wide cellAt had no upper
      // bound — a pointer dragged far below the grid persisted an
      // arbitrarily large row + a huge empty band).
      var maxRow = 0;
      snapshot.forEach(function(en) {
        if (en.row != null && en.row > maxRow) maxRow = en.row;
      });
      _drag = { key: key, grid: grid, item: item, dropped: false,
                id: item.getAttribute('data-pg-id'),
                gid: ++_gestSeq,
                maxRow: maxRow + 1,
                snapshot: snapshot };
      item.classList.add('painel-src');
    });
    document.addEventListener('dragover', function(e) {
      if (!_drag) return;
      e.preventDefault();
      var t = cellAt(_drag.grid, e.clientX, e.clientY);
      if (t.row > _drag.maxRow) t.row = _drag.maxRow;   // U3
      // THE LIVE PREVIEW — the Painel's own feel: the card lands at
      // the pointer cell NOW (the packer's pass-2 evicts the clash),
      // the grid repaints under the pointer; drop commits through
      // setEntries (which QUEUES when the settings GET hasn't landed —
      // U1), a cancel just drops the preview. The preview lives in
      // _live — a COPY, never a direct _layouts write (the v2.2.0.7
      // take wrote _layouts[key] here and threw mid-air when _layouts
      // was still null).
      var cards = (_views[_drag.key] || {}).cards || [];
      var entries = snapshotOf(entriesFor(_drag.key, cards));
      var me = null;
      entries.forEach(function(en) {
        if (en.id === _drag.id) me = en;
      });
      if (me) {
        me.row = t.row; me.col = t.col;
        _live = { key: _drag.key, entries: entries, gid: _drag.gid };
        applyGrid(_drag.grid);
      }
    });
    document.addEventListener('drop', function(e) {
      if (!_drag) return;
      e.preventDefault();
      _drag.dropped = true;   // dragend must not restore
      var d = _drag;
      _drag = null;
      d.item.classList.remove('painel-src');
      // COMMIT the preview through the save gate — setEntries queues
      // into _pending when the layouts haven't loaded (U1's fix: the
      // drop before the GET resolves now lands after the merge, and
      // entriesFor keeps reading _pending so the grid shows it too).
      // [v2.2.0.9] G3 — only the drag's OWN preview commits (gid);
      // [v2.2.0.9] G2 — the dropped card is the only dirty one.
      var entries = (_live && _live.key === d.key && _live.gid === d.gid)
        ? _live.entries : null;
      _live = null;
      if (entries) {
        setEntries(d.key, entries, [d.id], false, d.grid);
        applyGrid(d.grid);
        refreshManager();
      }
    });
    document.addEventListener('dragend', function() {
      if (!_drag) return;
      _drag.item.classList.remove('painel-src');
      // cancel — nothing was ever written: dropping the preview
      // restores the saved/pending state on the next applyGrid.
      // [v2.2.0.9] G3 — only the drag's OWN preview dies (an orphaned
      // preview from another gesture survives its owner)
      if (_live && _live.gid === _drag.gid) _live = null;
      applyGrid(_drag.grid);
      _drag = null;
    });
    // the ✕ hide — the entry stays in the layout with hidden:true
    document.addEventListener('click', function(e) {
      var x = e.target && e.target.closest
        ? e.target.closest('.pg-grid .painel-hide') : null;
      if (!x) return;
      var item = x.closest('.pg-item'), grid = gridOf(item);
      if (!item || !grid) return;
      var key = grid.getAttribute('data-pg-key');
      var id = item.getAttribute('data-pg-id');
      var cards = (_views[key] || {}).cards || [];
      var entries = entriesFor(key, cards);
      entries.forEach(function(en) {
        if (en.id === id) en.hidden = true;
      });
      // [v2.2.0.9] G2 — the hidden card is the only dirty one (the
      // whole default-derived list must not win the load merge)
      // [v2.2.1.16] openai 3 — the hide's OWN grid drives the writeback.
      setEntries(key, entries, [id], false, grid);
      item.style.display = 'none';
      refreshManager();
    });
    // the ◢ resize — live, gap-aware, one save on release. [v2.2.0.8]
    // the preview rides _live (a COPY of the view's entries — the
    // v2.2.0.7 take mutated the SAVED entry objects in place and
    // wrote _layouts directly, so a resize before the settings GET
    // landed was a no-op gesture and a failed GET left the panel
    // showing a layout that would never persist).
    document.addEventListener('pointerdown', function(e) {
      var grip = e.target && e.target.closest
        ? e.target.closest('.pg-grid .painel-resize') : null;
      if (!grip) return;
      var item = grip.closest('.pg-item'), grid = gridOf(item);
      if (!item || !grid) return;
      e.preventDefault();
      // [v2.2.0.9] G3 — a resize STARTING cancels an active DRAG first
      // (the twin of the dragstart guard above): the dead drag's class
      // and preview must not leak into the resize's own snapshot
      if (_drag) {
        try { _drag.item.classList.remove('painel-src'); } catch (err) {}
        if (_live && _live.gid === _drag.gid) _live = null;
        applyGrid(_drag.grid);
        _drag = null;
      }
      var key = grid.getAttribute('data-pg-key');
      var id = item.getAttribute('data-pg-id');
      var cards = (_views[key] || {}).cards || [];
      var entries = snapshotOf(entriesFor(key, cards));
      var entry = null;
      entries.forEach(function(en) { if (en.id === id) entry = en; });
      if (!entry) return;
      // [v2.2.0.10] G3 — POINTER OWNERSHIP (the openai review): a
      // SECOND pointerdown while a resize is live now CANCELS the
      // first gesture explicitly (its pointerup may never come — the
      // capture is on the old grip) instead of silently replacing
      // `_rs` mid-air and orphaning the first preview.
      if (_rs) _rsEnd(true);
      var cur = getComputedStyle(item);
      var curCol = parseInt((cur.gridColumn || '1').split(' ')[0], 10) || 1;
      // [v2.2.0.10] G3 — the gesture records the INITIATING POINTER:
      // only that pointer's up/cancel/move ends, cancels or drives
      // the resize (the old document-level handlers answered ANY
      // pointer — a second finger lifting could commit a resize it
      // never owned).
      _rs = { key: key, grid: grid, item: item, entry: entry,
              entries: entries, gid: ++_gestSeq,
              pid: e.pointerId,
              y: e.clientY, h: parseFloat(entry.height) || 1,
              col0: curCol - 1 };
      item.classList.add('painel-resizing');
      try { grip.setPointerCapture(e.pointerId); }
      catch (err) { /* the doc handlers carry the gesture */ }
    });
    document.addEventListener('pointermove', function(e) {
      if (!_rs) return;
      if (e.pointerId !== _rs.pid) return;   // G3 — only the owning pointer drives
      var grid = _rs.grid, cols = grid._pgCols || 6;
      var t = cellAt(grid, e.clientX, e.clientY);
      var span = Math.max(1, Math.min(cols, t.col - _rs.col0 + 1));
      // U4 — the pitch counts the gap (a 0.5 step = one more 38px
      // track + one more gap; the old /38 math undershot every step)
      var dh = (e.clientY - _rs.y) / (ROW_H + GAP);
      var h = Math.max(1, Math.min(9, Math.round(((_rs.h + dh) * 2)) / 2));
      _rs.entry.width = span >= cols ? 'full' : String(span);
      _rs.entry.height = h;
      _live = { key: _rs.key, entries: _rs.entries, gid: _rs.gid };
      applyGrid(grid);
    });
    function _rsEnd(cancel, pid) {
      if (!_rs) return;
      // [v2.2.0.10] G3 — an unrelated pointer (a second finger) never
      // ends another pointer's resize: only the gesture's OWN pid (or
      // an explicit programmatic end — pid undefined, the Esc door and
      // the cancel-both door) may commit or cancel.
      if (pid !== undefined && pid !== _rs.pid) return;
      _rs.item.classList.remove('painel-resizing');
      if (!cancel) {
        // commit through the gate — queued into _pending when the
        // layouts haven't loaded (the resize-before-load gesture).
        // [v2.2.0.9] G2 — the resized card is the only dirty one.
        // [v2.2.1.16] openai 3 — the resize's OWN grid drives the
        // writeback (never a hidden twin pane's column count).
        setEntries(_rs.key, _rs.entries, [_rs.entry.id], false,
                  _rs.grid);
        refreshManager();
      }
      _live = null;
      applyGrid(_rs.grid);
      _rs = null;
    }
    document.addEventListener('pointerup', function(e) { _rsEnd(false, e.pointerId); });
    document.addEventListener('pointercancel', function(e) { _rsEnd(true, e.pointerId); });
    document.addEventListener('keydown', function(e) {
      if (e.key === 'Escape' && _rs) { _rsEnd(true); }
    });
    // [v2.2.0.9] G3 — the cancel-both door (an authoritative layout
    // change — the ♻️ reset — must not leave a gesture mid-air): each
    // half is guarded, each drops only its OWN preview.
    _cancelGestures = function() {
      if (_drag) {
        try { _drag.item.classList.remove('painel-src'); } catch (err) {}
        if (_live && _live.gid === _drag.gid) _live = null;
        applyGrid(_drag.grid);
        _drag = null;
      }
      if (_rs) _rsEnd(true);
    };
  }

  // ── the 🔧 manager — a RIGHT-SIDE-PANEL section now (the user's
  //    ask: no more modal boxes; the manager reads ONLY the views
  //    whose grids are on the CURRENT page and VISIBLE) ──────────────
  function pageTag() {
    var p = location.pathname;
    if (p.indexOf('/webui/company/') === 0) return 'company';
    var m = p.match(/^\/webui\/([a-z]+)/);
    if (!m) return 'dashboard';
    return m[1] === 'webui' ? 'dashboard' : m[1];
  }

  function visibleViews() {
    // [v2.2.0.10] THE CATALOG IS PAGE-SCOPED, not pane-visibility-scoped
    // (deepseek #9 — "the manager can only manage the active family's
    // grid"): a view whose grid EXISTS in the DOM — even inside a
    // hidden pane (the ticker page's four family panes, the carteira's
    // view panes) — belongs to the current page and must be manageable
    // without first navigating to it. The old offsetParent test listed
    // only the visible pane, so the ETF cards could not be rearranged
    // from the Ações tab. A registered view with NO grid node (its
    // pane never rendered here) stays off the list.
    var page = pageTag();
    var out = [];
    _pageKeys.forEach(function(key) {
      var v = _views[key] || {};
      if (v.page !== page) return;
      var grids = document.querySelectorAll(
        '.pg-grid[data-pg-key="' + key + '"]');
      if (!grids.length) return;
      out.push(key);
    });
    return out;
  }

  function viewLabel(key) {
    var parts = key.split(':');
    if (parts[0] === 'macro') {
      return '🌎 Macro — ' + (parts[1] || '').replace(/-/g, ' ');
    }
    // [v2.2.0.10] the ticker families get their own label (they joined
    // the manager's catalog with the page-scoped sweep)
    if (parts[0] === 'ticker') {
      var fam = { acoes: 'Ações', bdr: 'BDR', etf: 'ETF',
                  fii: 'FII', busca: 'Busca' }[parts[1]] || parts[1];
      return '🏷️ Ticker — ' + fam;
    }
    if (parts[0] === 'mercado') {
      return '📈 Mercado — ' + (parts.slice(1).join(' / ') || '')
        .replace(/-/g, ' ');
    }
    if (parts[0] === 'carteira') {
      return '💼 Carteira — ' + (parts.slice(1).join(' ') || '')
        .replace(/-/g, ' ');
    }
    if (parts[0] === 'tools') {
      return '🧰 Ferramentas — ' + (parts[1] || '');
    }
    return key.replace(/-/g, ' ');
  }

  // [v2.2.0.8] U7 — the width VOCABULARY the resize writes and the
  // manager's select now SHARE: 1..8 columns + full (the old select
  // only knew small/medium/large/full, so a card resized to "2" read
  // as "S · 1 col" in the manager — a lie that overwrote the real
  // size on the next edit).
  function widthValOf(w) {
    if (w === 'full') return 'full';
    if (w === 'small') return '1';
    if (w === 'medium') return '2';
    if (w === 'large') return '3';
    var n = parseInt(w, 10);
    return (isFinite(n) && n >= 2 && n <= 8) ? String(n) : '1';
  }

  function managerHtml() {
    var keys = visibleViews();
    if (_loadFailed) {
      return '<div class="error">Falha ao carregar os layouts salvos — ' +
        'tentar de novo antes de editar evita sobrescrever.</div>' +
        '<button type="button" class="settings-btn sp-retry-btn" ' +
        'data-pg-retry>Tentar novamente</button>';
    }
    if (!keys.length) {
      return '<div class="cart-empty"><h3>🧩 Gerenciar Grid</h3>' +
        '<p>Nenhum KPI visível nesta página ainda — os grids chegam ' +
        'junto com os KPIs que as páginas exibirem.</p></div>';
    }
    var h = '';
    keys.forEach(function(key) {
      var cards = (_views[key] || {}).cards || [];
      var entries = entriesFor(key, cards);
      var inL = {};
      entries.forEach(function(e) { inL[e.id] = e; });
      h += '<section class="cart-manage-sec" data-pg-sec="' + esc(key) +
        '"><h4>' + esc(viewLabel(key)) + '</h4>' +
        '<ul class="cart-manage-list">';
      cards.forEach(function(c) {
        var e = inL[c.id];
        var visible = !!e && !e.hidden;   // U2 — the checkbox reads hidden
        var w = widthValOf(e ? e.width : 'small');
        var hh = e ? (parseFloat(e.height) || 1) : 1;
        h += '<li><label class="hm-row">' +
          '<input type="checkbox" data-pgm-vis="' + esc(key) + '|' +
          esc(c.id) + '"' + (visible ? ' checked' : '') + '> ' +
          esc(c.label || c.id) + '</label>' +
          '<span class="hm-row-ctl">' +
          '<select class="settings-select" data-pgm-size="' + esc(key) +
          '|' + esc(c.id) + '">';
        var W_OPTS = [['1', 'S · 1 col'], ['2', 'M · 2 cols'],
                      ['3', 'L · 3 cols'], ['4', '4 cols'],
                      ['5', '5 cols'], ['6', '6 cols'],
                      ['7', '7 cols'], ['8', '8 cols'],
                      ['full', 'Full · linha']];
        W_OPTS.forEach(function(o) {
          h += '<option value="' + o[0] + '"' + (w === o[0] ? ' selected' : '') +
            '>' + o[1] + '</option>';
        });
        h += '</select>' +
          '<select class="settings-select" data-pgm-h="' + esc(key) + '|' +
          esc(c.id) + '">';
        for (var i = 1; i <= 9; i += 0.5) {
          h += '<option value="' + i + '"' + (Math.abs(hh - i) < 0.01
            ? ' selected' : '') + '>' + String(i).replace('.', ',') +
            '</option>';
        }
        h += '</select></span></li>';
      });
      h += '</ul>' +
        '<button type="button" class="settings-btn" data-pgm-reset="' +
        esc(key) + '">♻️ Restaurar padrão</button></section>';
    });
    return h;
  }

  function managerBind() {
    var host = document.getElementById('sp-grids-body');
    if (!host || host._pgBound) return;
    host._pgBound = true;
    host.addEventListener('change', function(e) {
      var t = e.target;
      var vis = t.getAttribute && t.getAttribute('data-pgm-vis');
      var size = t.getAttribute && t.getAttribute('data-pgm-size');
      var hh = t.getAttribute && t.getAttribute('data-pgm-h');
      if (!vis && !size && !hh) return;
      var pair = (vis || size || hh).split('|');
      var key = pair[0], id = pair.slice(1).join('|');
      var cards = (_views[key] || {}).cards || [];
      var entries = entriesFor(key, cards);
      var hit = null;
      entries.forEach(function(en) { if (en.id === id) hit = en; });
      if (vis) {
        if (t.checked && !hit) {
          entries.push({ id: id, width: 'small', height: 1 });
        } else if (hit) {
          hit.hidden = !t.checked;
        }
      } else if (hit) {
        if (size) hit.width = t.value;
        if (hh) hit.height = parseFloat(t.value) || 1;
      }
      // [v2.2.0.9] G2 — the edited card is the only dirty one (the
      // list is default-derived pre-load; only the touched entry may
      // win the merge). [v2.2.0.9] G6 — null the signature so the
      // next sweep repaints (this write changes entries, not views)
      // [v2.2.1.16] openai 3 — the manager's edit resolves the view's
      // LIVE grid (the first VISIBLE pane — never the first DOM match).
      setEntries(key, entries, [id], false, null);
      invalidate(key);
      if (vis) { host.innerHTML = managerHtml(); _mgrKeys = null; }
    });
    host.addEventListener('click', function(e) {
      var rst = e.target && e.target.closest
        ? e.target.closest('[data-pgm-reset]') : null;
      if (rst) {
        var key = rst.getAttribute('data-pgm-reset');
        // [v2.2.0.9] G2 — `whole`: the pending reset REPLACES the view
        // (a null dirty record is the merge's whole-replace case); the
        // same _mgrKeys null as above
        setEntries(key, [], null, true, null);
        invalidate(key);
        host.innerHTML = managerHtml();
        _mgrKeys = null;
        return;
      }
      var rtry = e.target && e.target.closest
        ? e.target.closest('[data-pg-retry]') : null;
      // [v2.2.0.9] the retry used to pass the HOST ELEMENT as the
      // loadSettings callback — cb() called a DOM node (a TypeError
      // the moment the GET settled, the manager stuck on the error)
      if (rtry) {
        _loadFailed = false;
        loadSettings(function() { renderManager(); });
      }
    });
  }

  function loadSettings(cb) {
    // [v2.2.0.10] G4 — THE LOAD FENCE: every load captures its own
    // generation; a stale GET (one that started before a reset bumped
    // the generation) renders NOTHING — the old take let a pre-reset
    // GET that resolved late publish its pre-reset `_layouts` over
    // the reset's fresh state (the openai review's "old settings GET
    // completes after the reset GET" race).
    var myGen = ++_loadGen;
    fetch('/api/webui/settings')
      .then(function(r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then(function(j) {
        if (myGen !== _loadGen) return;   // a newer load (or a reset) owns the state
        _layouts = loadedMap(j);
        // U3/[v2.2.0.8] U2 — the pre-load mutations merge PER-CARD into
        // the loaded view: the pending entry list was built off the
        // DEFAULTS (the saved layout is unknowable before the GET),
        // and the old whole-view assignment _layouts[k] = _pending[k]
        // threw the user's saved arrangement away when a hide/resize
        // happened before the GET landed.
        // [v2.2.0.9] G2 — the merge now keys on the DIRTY SET: the
        // pending edit wins only for the cards the caller TOUCHED;
        // every other card keeps its saved placement (the old merge
        // took every pending entry — and the pending list carried
        // EVERY card, so one pre-load edit flattened the whole saved
        // view back to defaults). A NULL dirty record (the manager's
        // ♻️ per-view reset) replaces the whole view — the reset case.
        // [v2.2.0.10] G2 — NO ORPHANS (the openai review): a dirty
        // card that vanished from the current registration (a
        // conditional card whose data stopped shipping) must not be
        // persisted as a zombie entry — it would sit invisible until
        // its id someday returns. The dirty append now intersects
        // with the view's REGISTERED card ids (unknown views keep
        // every pending entry — their registration hasn't happened
        // yet, and dropping would lose the edit).
        Object.keys(_pending).forEach(function(k) {
          var dirty = _dirty[k];
          if (!dirty) {
            _layouts[k] = _pending[k];
            return;
          }
          var saved = _layouts[k] || [];
          var reg = {};
          var cards = ((_views[k] || {}).cards) || [];
          if (cards.length) {
            cards.forEach(function(c) { reg[c.id] = true; });
          }
          var by = {};
          saved.forEach(function(e) { by[e.id] = e; });
          _pending[k].forEach(function(e) {
            if (dirty[e.id] && (!cards.length || reg[e.id])) by[e.id] = e;
          });
          var savedIds = {};
          saved.forEach(function(e) { savedIds[e.id] = true; });
          _layouts[k] = saved.map(function(e) { return by[e.id] || e; })
            .concat(_pending[k].filter(function(e) {
              return dirty[e.id] && !savedIds[e.id]
                && (!cards.length || reg[e.id]);
            }));
        });
        // [v2.2.1.16] openai 4 — THE PRE-LOAD MUTATIONS RIDE THE
        // WRITEBACK TOO: a drop/resize/hide committed while the settings
        // GET was still in flight parked in _pending (setEntries' early
        // return never reached packInto), and the merge above used to
        // clear _pending/_dirty and stop — the merged entries kept the
        // gesture's RAW coordinates, nothing scheduled a save, and the
        // edit only persisted if the user made a LATER edit. The merged
        // views now pack against the LIVE grid (the visible pane for
        // the key — applyGrid below has just refreshed its columns) and
        // the whole merged state saves: the pre-load edit is the
        // persisted truth on its own, never a passenger.
        var _mergedKeys = Object.keys(_pending);
        _pending = {};
        _dirty = {};
        _loadFailed = false;
        _resetting = false;   // the load that lands clears the reset state (the reset's own refresh GET arrives here)
        Array.prototype.forEach.call(
          document.querySelectorAll('.pg-grid'), function(g) {
            applyGrid(g);
          });
        _mergedKeys.forEach(function(k) {
          var g = _pgGridFor(k, null);
          if (g && _layouts[k] && _layouts[k].length) {
            packInto(_layouts[k], _pgColsFor(g));
          }
        });
        if (_mergedKeys.length) scheduleSave();
        if (cb) cb();
      })
      .catch(function() {
        if (myGen !== _loadGen) return;   // a newer load owns the state
        // the layouts are UNKNOWN (not empty) — mutations keep queuing,
        // nothing saves, the manager offers the retry
        _loadFailed = true;
        _resetting = false;
        if (cb) cb();
      });
  }

  // [v2.2.0.8] U8 — THE OPEN/RENDER SPLIT: openManager ONLY opens the
  // panel (window.__spOpen('grids') → setSection → ensureSection →
  // renderManager); the BODY render is renderManager alone, so the
  // v2.2.0.7 re-entrant path (openManager → __spOpen → ensureSection →
  // openManager again — two renders, two settings GETs) is gone.
  function openManager() {
    if (typeof window.__spOpen === 'function') {
      window.__spOpen('grids');
    }
  }

  function renderManager() {
    var host = document.getElementById('sp-grids-body');
    if (!host) return;
    // [v2.2.0.9] G6 — every successful paint records the SIGNATURE
    // too (a direct renderManager used to leave _mgrKeys stale, so
    // the setSection re-open refresh repainted a fresh body again)
    if (_loadFailed) {
      host.innerHTML = managerHtml();
      _mgrKeys = managerSig();
      managerBind();
      return;
    }
    if (_layouts == null) {
      host.innerHTML = '<span class="loading">Carregando configurações…</span>';
      loadSettings(function() {
        host.innerHTML = managerHtml();
        _mgrKeys = managerSig();
      });
    } else {
      host.innerHTML = managerHtml();
      _mgrKeys = managerSig();
    }
    managerBind();
  }

  var _mgrKeys = null;
  // [v2.2.0.9] G6 — the signature computation lives here so a direct
  // renderManager paint can record it too (the re-open refresh in
  // setSection repaints on the NULL signature — a fresh paint must
  // re-arm the no-op or the body paints twice)
  function managerSig() {
    return visibleViews().map(function(key) {
      return key + ':' + (((_views[key] || {}).cards) || [])
        .map(function(c) { return c.id; }).join(',');
    }).join('|');
  }
  function refreshManager() {
    var host = document.getElementById('sp-grids-body');
    if (!host || !window._sidePanel || !window._sidePanel.open
        || window._sidePanel.sec !== 'grids') { _mgrKeys = null; return; }
    // [v2.2.0.8] U5 — the signature carries the CARD IDS too: a view
    // that re-registers with a different card list on the same key
    // (the carteira wall after a user rename) never repainted the
    // manager before. Never mid-edit on the same view set.
    var sig = managerSig();
    if (sig === _mgrKeys) return;
    _mgrKeys = sig;
    host.innerHTML = managerHtml();
  }

  // [v2.2.0.8] THE 🔧 HEADER BUTTONS ARE RETIRED — the user's ask:
  // “instead of box that opens lets make all 🔧 Gerenciar Grid open
  // right side bar like ⚙️ Configurações” — the 🧩 Gerenciar Grid tab
  // in the panel's rail IS the door now (every page, scoped to the
  // views visible on the current page); the per-page 🔧 injections
  // (company ⭐/💾 slot, the Carteira actions, the subtab rows) are
  // gone — the injector itself left with them.

  // ── boot ──────────────────────────────────────────────────────────
  function init() {
    _pageKeys = [];
    if (_mo) return;
    if (typeof MutationObserver !== 'undefined') {
      _mo = new MutationObserver(function(muts) {
        // rAF-batched — busy pages mutate constantly; one sweep a
        // frame. The QUEUE always takes the batch FIRST (the early
        // return when a frame is pending must never DROP mutations —
        // the carteira page's grid insert rode a dropped batch and
        // never applied).
        _pgMuts = (_pgMuts || []).concat(muts);
        if (window.__pgRaf) return;
        window.__pgRaf = requestAnimationFrame(function() {
          window.__pgRaf = 0;
          var batch = _pgMuts;
          _pgMuts = [];
          sweep(batch);
        });
      });
      _mo.observe(document.body, { childList: true, subtree: true });
    }
    initGestures();
    loadSettings(function() { refreshManager(); });
  }
  var _pgMuts = [];

  // [v2.2.0.8] U9 — the Global reset must be AUTHORITATIVE: the
  // caller cancels the pending debounced save before the reset PUT,
  // so an older timer can never write the old layouts back after the
  // reset landed. [v2.2.0.9] G4 — the fence is the GENERATION now (a
  // cleared timer alone couldn't stop an ALREADY-QUEUED chain write),
  // and any live gesture dies with it (_cancelGestures).
  // [v2.2.0.10] G4 — THE RESET IS A STATE TRANSITION (the openai
  // review): the old take only cancelled older writes, leaving the
  // STALE `_layouts` snapshot live in memory — a grid edit between
  // the reset's PUT and its refresh GET called setEntries against the
  // old map, queued a save, and resurrected the layouts the reset had
  // just wiped. The reset now (a) drops `_layouts` to a transient
  // empty state, (b) raises the load generation so in-flight GETs
  // from before the reset can never publish, and (c) parks the
  // system in `_resetting` — mutations queue in _pending, saves are
  // refused — until the reset's own refresh GET lands and owns the
  // new state.
  function cancelPendingSave() {
    _saveGen++;
    _loadGen++;          // in-flight settings GETs are dead the moment the reset starts
    if (_saveT) { clearTimeout(_saveT); _saveT = null; }
    _pending = {};
    _dirty = {};
    _live = null;
    if (_cancelGestures) _cancelGestures();
  }

  // [v2.2.0.9] G4 — the reset the 🛠️ Global ♻️ button calls: bump the
  // generation (every queued save dies at the fence), clear the
  // queues + any live gesture, then chain the reset PUT onto the SAME
  // serialized chain the saves ride — it lands strictly AFTER any
  // in-flight save, so an older write can never complete after it
  // (the old handler fired its PUT in parallel and lost the race).
  // [v2.2.0.10] G4 — and the MEMORY is wiped too (see
  // cancelPendingSave): `_resetting` refuses saves + queues mutations
  // until the refresh GET repopulates `_layouts` from the server's
  // now-authoritative (empty) store.
  function resetLayouts(done, fail) {
    // [v2.2.0.11] G4 — THE FAILURE SNAPSHOT (the openai review's P1:
    // a failed reset left `_layouts = {}` — the wipe had already run,
    // so the client carried an empty map that a later save could
    // persist as a destructive partial reset). The pre-reset map is
    // snapshotted FIRST; the catch path RESTORES it and re-applies
    // every grid, so a failed reset is a no-op instead of a wipe.
    var _preReset = null;
    if (_layouts && typeof _layouts === 'object') {
      _preReset = {};
      for (var _k in _layouts) {
        if (Object.prototype.hasOwnProperty.call(_layouts, _k)) {
          _preReset[_k] = JSON.parse(JSON.stringify(_layouts[_k]));
        }
      }
    }
    cancelPendingSave();
    _resetting = true;
    _layouts = {};       // the stale snapshot dies with the reset — no resurrection window
    Array.prototype.forEach.call(
      document.querySelectorAll('.pg-grid'), function(g) {
        applyGrid(g);
      });
    _saveChain = _saveChain.then(function() {
      return fetch('/api/webui/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 'page.grids': {} })
      }).then(function(r) { return r.ok ? r.json() : null; });
    }).then(function(ok) {
      if (!ok) throw new Error('save failed');
      loadSettings(function() {
        refreshManager();
        if (done) done();
      });
    }).catch(function() {
      // the PUT failed — the reset never became authoritative. The
      // pre-reset snapshot comes BACK (the empty-map hole the review
      // named): the grids re-apply, the parked mutations (queued in
      // _pending during the window) stay queued, and later edits
      // save against the restored state instead of persisting a
      // destructive empty layout.
      _resetting = false;
      if (_preReset) {
        _layouts = _preReset;
      }
      Array.prototype.forEach.call(
        document.querySelectorAll('.pg-grid'), function(g) {
          applyGrid(g);
        });
      refreshManager();
      if (fail) fail();
    });
  }

  return {
    init: init, kpis: kpis, applyGrid: applyGrid, repaint: invalidate,
    openManager: openManager, renderManager: renderManager,
    refreshManager: refreshManager, cancelPendingSave: cancelPendingSave,
    resetLayouts: resetLayouts,
    invalidate: invalidate, entriesFor: entriesFor, slug: slug,
    visibleViews: visibleViews, loadSettings: loadSettings,
    _views: function() { return _views; },
    _layouts: function() { return _layouts; }
  };
})();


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

