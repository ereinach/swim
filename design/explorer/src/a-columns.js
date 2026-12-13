/* A · Columns: Finder's Miller columns, each folder of the path side by side, the preview at the end. */
const X = { s: 'local', path: ['swim', 'web'], sel: 'core.js', q: '', pending: new Set() };
const META = { letter: 'A', name: 'Columns with a preview',
  best: 'seeing where you are and what is beside it; moving through deep trees (code, a server) with the mouse or the arrows, a file read without opening it.',
  cost: 'width: past three levels the columns scroll sideways, and narrow it shows one column at a time, so it loses what makes it good. Thumbnails stay small.',
  tryit: 'Try: the arrows ← ↑ ↓ →, <b>Archive/</b> (empty), the <b>Server</b> or <b>Drive</b> switch (loading), the search (“stpy”), then Narrow.' };

const STYLE = `
.fx .top { display: flex; align-items: center; gap: 10px; padding: 10px 12px; border-bottom: .5px solid var(--line); flex-wrap: wrap; }
.fx .top .crumbs { flex: 1 1 200px; }
.fx .top .search { flex: 0 1 220px; }
.fx .top .icb { flex: none; width: 30px; height: 30px; border-radius: 8px; display: flex; align-items: center; justify-content: center; }
.fx .top .icb:hover { background: var(--tint); }
.fx .body { flex: 1 1 auto; min-height: 0; display: flex; }
.fx .cols { flex: 1 1 auto; min-width: 0; display: flex; overflow-x: auto; scroll-behavior: smooth; }
.fx .col { flex: 0 0 220px; min-width: 0; border-right: .5px solid var(--line); overflow-y: auto; padding: 6px; display: flex; flex-direction: column; position: relative; }
.fx .col.results { flex: 1 1 auto; }
.fx .row { display: flex; align-items: center; gap: 8px; min-height: 30px; padding: 0 8px; border-radius: 7px; color: var(--soft); text-align: left; width: 100%; flex: none; }
.fx .row:hover { background: var(--tint); color: var(--fg); }
.fx .row .nm { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fx .row .ch { color: var(--faint); display: flex; }
.fx .row.trail { background: var(--tint); color: var(--fg); }
.fx .row.on { background: var(--fill); color: var(--onfill); font-weight: 500; }
.fx .row.on .ic, .fx .row.on .ch, .fx .row.on .sub { color: inherit; opacity: .85; }
.fx .row .sub { display: block; font-size: 11px; color: var(--mu); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fx .row.two { min-height: 40px; }
.fx .skelrow { pointer-events: none; }
.fx .pane { flex: 0 0 300px; min-width: 0; border-left: .5px solid var(--line); padding: 16px; overflow-y: auto; }
.fx .foot { display: flex; justify-content: space-between; gap: 12px; padding: 6px 14px; border-top: .5px solid var(--line); font-size: 11.5px; color: var(--mu); }
.fx .col .empty { padding: 20px 8px; }
.fx .col .empty .art svg { width: 32px; height: 32px; }
.fx .top .back { display: none; }
@container fx (max-width: 560px) {
  .fx .top .search { flex: 1 1 100%; order: 3; }
  .fx .col { flex: 1 1 auto; border-right: 0; }
  .fx .col:not(.last) { display: none; }
  .fx .pane { flex: 1 1 auto; border-left: 0; }
  .fx.file .cols { display: none; }
  .fx:not(.file) .pane { display: none; }
  .fx .top .back { display: flex; }
  .fx .foot .keys { display: none; }
}`;

const folderOf = () => X.path;
function column(path, i, last) {
  const key = X.s + ':' + path.join('/');
  if (!isLoaded(X.s, path)) {
    if (!X.pending.has(key)) { X.pending.add(key); list(X.s, path).then(() => { X.pending.delete(key); draw(); }); }
    return `<div class="col ${last ? 'last' : ''}"><div class="loadline" style="top:0"></div>${loadingRows(6)}</div>`;
  }
  const kids = sorted(nodeAt(X.s, path).children);
  const pick = path.length < X.path.length ? X.path[path.length] : X.sel;
  if (!kids.length) return `<div class="col ${last ? 'last' : ''}">${emptyFolder(path[path.length - 1] || src(X.s).root.name)}</div>`;
  return `<div class="col ${last ? 'last' : ''}" data-depth="${i}" role="listbox">${kids.map((c) => {
    const on = c.name === pick;
    const active = (last && X.sel) || (!X.sel && path.length === X.path.length - 1);   /* the deepest pick is filled, the trail to it tinted */
    const cls = on ? (active ? 'on' : 'trail') : '';
    return `<button class="row ${cls}" role="option" aria-selected="${on}" data-depth="${i}" data-name="${esc(c.name)}">${icon(c)}<span class="nm">${esc(c.name)}</span>${c.dir ? `<span class="ch">${UI.chev}</span>` : ''}</button>`;
  }).join('')}</div>`;
}
function draw() {
  const fx = $('#fx');
  const s = src(X.s), cur = nodeAt(X.s, X.path);
  let cols;
  if (X.q) {
    const hits = search(X.s, X.q);
    cols = `<div class="col results last">${hits.length ? hits.map((h) => `<button class="row two ${X.sel === h.full ? 'on' : ''}" data-hit="${esc(h.full)}">${icon(h.node)}<span class="nm">${marked(h.node.name, h.idx.filter((j) => j >= h.full.length - h.node.name.length).map((j) => j - (h.full.length - h.node.name.length)))}<span class="sub">${esc(h.path.slice(0, -1).join(' / ') || s.root.name)}</span></span></button>`).join('') : noMatch(X.q)}</div>`;
  } else {
    cols = Array.from({ length: X.path.length + 1 }, (_, i) => column(X.path.slice(0, i), i, i === X.path.length)).join('');
  }
  const selPath = X.q ? (X.sel ? X.sel.split('/') : null) : X.sel ? [...X.path, X.sel] : null;
  const file = selPath && nodeAt(X.s, selPath);
  const pane = file ? preview(X.s, selPath) : cur && isLoaded(X.s, X.path) ? preview(X.s, X.path) : '';
  fx.className = 'fx' + (file ? ' file' : '');
  const count = cur && cur.dir && isLoaded(X.s, X.path) ? `${cur.children.length} items in ${esc(cur.name)}` : 'Loading…';
  fx.innerHTML = `<div class="top">
      ${sourceSwitch(X.s)}
      <button class="icb back" data-act="up" aria-label="Back">${UI.back}</button>
      ${crumbs(X.s, X.path, S.narrow ? 2 : 5)}
      <label class="search">${UI.search}<input id="q" placeholder="Search ${esc(s.name)}" value="${esc(X.q)}" autocomplete="off"></label>
      ${s.wait ? `<button class="icb" data-act="reload" title="Fetch again">${UI.reload}</button>` : ''}
    </div>
    <div class="body"><div class="cols" id="cols">${cols}</div><aside class="pane">${pane}</aside></div>
    <div class="foot"><span>${X.q ? 'Results across ' + esc(s.name) : count}</span><span class="keys"><kbd>←</kbd> <kbd>→</kbd> move · <kbd>↑</kbd> <kbd>↓</kbd> pick · <kbd>/</kbd> search</span></div>`;
  const c = $('#cols'); c.scrollLeft = c.scrollWidth;
  const q = $('#q'); q.oninput = () => { X.q = q.value; X.sel = null; draw(); const n = $('#q'); n.focus(); n.setSelectionRange(n.value.length, n.value.length); };
}
function onclick(e) {
  const t = e.target;
  const srcb = t.closest('[data-src]'); if (srcb) { X.s = srcb.dataset.src; X.path = []; X.sel = null; X.q = ''; return draw(); }
  const cr = t.closest('[data-crumb]'); if (cr) { X.path = X.path.slice(0, +cr.dataset.crumb); X.sel = null; return draw(); }
  const hit = t.closest('[data-hit]');
  if (hit) {
    const p = hit.dataset.hit.split('/'), n = nodeAt(X.s, p);
    if (n.dir) { X.q = ''; X.path = p; X.sel = null; } else X.sel = hit.dataset.hit;
    if (e.detail === 2 && !n.dir) { X.q = ''; X.path = p.slice(0, -1); X.sel = p[p.length - 1]; }
    return draw();
  }
  const row = t.closest('.row[data-name]');
  if (row) {
    const d = +row.dataset.depth, base = X.path.slice(0, d), n = nodeAt(X.s, [...base, row.dataset.name]);
    if (n.dir) { X.path = [...base, n.name]; X.sel = null; } else { X.path = base; X.sel = n.name; }
    return draw();
  }
  const a = t.closest('[data-act]');
  if (a && a.dataset.act === 'up') { if (X.sel) X.sel = null; else X.path = X.path.slice(0, -1); return draw(); }
  if (a && a.dataset.act === 'reload') { forget(X.s); return draw(); }
  if (a && a.dataset.act === 'clearq') { X.q = ''; return draw(); }
  actions(e, X.s, X.q && X.sel ? X.sel.split('/') : X.sel ? [...X.path, X.sel] : X.path);
}
function onkey(e) {
  if (e.key === '/' && document.activeElement.id !== 'q') { e.preventDefault(); return $('#q').focus(); }
  if (document.activeElement.id === 'q') { if (e.key === 'Escape') { X.q = ''; draw(); } return; }
  const kids = (p) => (nodeAt(X.s, p) && isLoaded(X.s, p) ? sorted(nodeAt(X.s, p).children) : []);
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    const inLast = X.sel !== null || !X.path.length;
    const base = inLast ? X.path : X.path.slice(0, -1), list = kids(base); if (!list.length) return;
    const curName = inLast ? X.sel : X.path[X.path.length - 1];
    const i = Math.max(0, Math.min(list.length - 1, list.findIndex((c) => c.name === curName) + (e.key === 'ArrowDown' ? 1 : -1)));
    const n = list[i]; if (n.dir) { X.path = [...base, n.name]; X.sel = null; } else { X.path = base; X.sel = n.name; }
    draw();
  }
  if (e.key === 'ArrowRight') { const k = kids(X.path); if (!X.sel && k.length) { e.preventDefault(); const n = k[0]; if (n.dir) X.path = [...X.path, n.name]; else X.sel = n.name; draw(); } }
  if (e.key === 'ArrowLeft') { e.preventDefault(); if (X.sel) { X.sel = null; } else if (X.path.length) { X.path = X.path.slice(0, -1); } draw(); }
}
document.head.insertAdjacentHTML('beforeend', `<style>${STYLE}</style>`);
frame(META, draw);
$('#stage').addEventListener('click', onclick);
document.addEventListener('keydown', onkey);
