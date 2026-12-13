/* E · Columns and grid: one explorer, two views of the same folder, a toggle between them. The view is kept per source:
   Drive opens in the grid, a computer or a server in columns, until the owner switches. */
const X = { s: 'local', path: ['swim', 'web'], sel: 'core.js', q: '', box: false, view: { local: 'columns', remote: 'columns', drive: 'grid' }, pending: new Set() };
const META = { letter: 'E', name: 'Columns and grid, one toggle',
  best: 'one explorer for everything: columns to find your way through code and servers, a grid to recognise photos and Drive files by their look. Same path, same selection, same preview in both.',
  cost: 'two views to build and keep in step instead of one; the grid still needs thumbnails fetched. Narrow, columns show one level at a time.',
  tryit: 'Try: the <b>toggle</b> top right (or <kbd>G</kbd>), the Drive switch (opens in the grid, each source keeps its own view), a photo then double click (lightbox), the arrows, the search (“stpy”), then Narrow.' };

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
}
.fx .scroll { flex: 1 1 auto; min-width: 0; overflow: auto; padding: 0 16px 20px; display: flex; flex-direction: column; }
.fx h3 { margin: 10px 0 8px; font-size: 12px; font-weight: 500; color: var(--mu); }
.fx .folders { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 8px; }
.fx .fold { display: flex; align-items: center; gap: 10px; min-height: 44px; padding: 0 12px; border-radius: 10px; background: var(--tint); color: var(--fg); text-align: left; }
.fx .fold:hover { box-shadow: inset 0 0 0 1px var(--ac); }
.fx .fold .nm { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fx .fold small { color: var(--mu); }
.fx .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(var(--card), 1fr)); gap: 12px; }
.fx .card { display: flex; flex-direction: column; gap: 0; border-radius: 12px; border: .5px solid var(--line); overflow: hidden; text-align: left; color: var(--fg); background: var(--bg); transition: box-shadow .12s, transform .12s; }
.fx .card:hover { box-shadow: 0 6px 20px rgb(0 0 0 / .1); }
.fx .card.on { box-shadow: 0 0 0 2px var(--ac); border-color: transparent; }
.fx .thumb { aspect-ratio: 4 / 3; background: var(--tint); overflow: hidden; display: flex; align-items: center; justify-content: center; position: relative; }
.fx .thumb > svg { width: 100%; height: 100%; display: block; }
.fx .thumb .pvpage { width: 52%; margin: 0; padding: 9% 8%; gap: 4px; }
.fx .thumb .pvpage i { height: 3px; } .fx .thumb .pvpage i.h { height: 5px; }
.fx .thumb pre { margin: 0; padding: 10px; width: 100%; height: 100%; font: 7.5px/1.5 'IBM Plex Mono', monospace; color: var(--soft); overflow: hidden; white-space: pre; }
.fx .thumb .pvsheet { font-size: 7.5px; margin: 8px; width: calc(100% - 16px); background: var(--bg); }
.fx .thumb .pvsheet td, .fx .thumb .pvsheet th { padding: 2px 4px; }
.fx .thumb .big { color: var(--mu); }
.fx .thumb .badge { position: absolute; left: 8px; bottom: 8px; padding: 1px 6px; border-radius: 5px; background: rgb(0 0 0 / .45); color: #fff; font-size: 10px; font-weight: 500; }
.fx .card .cap { display: flex; align-items: center; gap: 8px; padding: 8px 10px; min-width: 0; }
.fx .card .cap > div { min-width: 0; }
.fx .card .cap b { display: block; font-weight: 500; font-size: 12.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fx .card .cap small { display: block; color: var(--mu); font-size: 11px; white-space: nowrap; }
.fx .card.sk .thumb { background: none; } .fx .card.sk .thumb .skel { width: 100%; height: 100%; border-radius: 0; }
.fx .drop { margin-top: 12px; flex: 1 1 auto; border: 1.5px dashed var(--line); border-radius: 14px; display: flex; }
.fx .lb { position: absolute; inset: 0; z-index: 6; background: color-mix(in srgb, var(--bg) 88%, transparent); backdrop-filter: blur(6px); display: flex; flex-direction: column; }
.fx .lb .bar { display: flex; align-items: center; gap: 10px; padding: 10px 14px; }
.fx .lb .bar b { flex: 1 1 auto; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fx .lb .stagei { flex: 1 1 auto; min-height: 0; display: flex; align-items: center; gap: 10px; padding: 0 10px 18px; }
.fx .lb .shown { flex: 1 1 auto; min-width: 0; height: 100%; display: flex; align-items: center; justify-content: center; }
.fx .lb .shown > * { max-width: 100%; max-height: 100%; width: min(720px, 100%); border-radius: 10px; overflow: hidden; box-shadow: 0 12px 40px rgb(0 0 0 / .2); background: var(--tint); }
.fx .lb .shown svg { display: block; width: 100%; height: auto; }
.fx .lb .nav { flex: none; width: 40px; height: 40px; border-radius: 50%; background: var(--tint); display: flex; align-items: center; justify-content: center; }
.fx .lb .nav:disabled { opacity: .3; }
.fx .vt { display: inline-flex; padding: 2px; border-radius: 9px; background: var(--tint); flex: none; }
.fx .vt button { width: 32px; height: 28px; border-radius: 7px; display: flex; align-items: center; justify-content: center; }
.fx .vt button.on { background: var(--bg); color: var(--fg); box-shadow: 0 1px 3px rgb(0 0 0 / .12); }
.fx .scroll { padding-top: 6px; }
.fx .lb .icb { width: 32px; height: 32px; border-radius: 8px; display: flex; align-items: center; justify-content: center; }
@container fx (max-width: 560px) {
  .fx .grid { --card: 140px !important; gap: 8px; }
  .fx .folders { grid-template-columns: 1fr 1fr; }
  .fx.grid.file .scroll { display: none; }
}`;
const COLS = SV(15, '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M9.2 4.5v15M14.8 4.5v15"/>');
const view = () => X.view[X.s];
if (new URLSearchParams(location.search).has('drive')) { X.s = 'drive'; X.path = ['Photos']; X.sel = 'Offsite 02.jpg'; }   /* ?drive opens the grid */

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
function thumb(n) {
  const k = kindOf(n);
  if (k === 'image') return art(n.name, 240, 180);
  if (k === 'video') return art(n.name, 240, 180) + '<span class="badge">▶ 1:42</span>';
  if (k === 'pdf' || k === 'doc') return SAMPLE[k](n);
  if (k === 'sheet') return SAMPLE.sheet(n);
  if (k === 'slides') return `<div style="width:78%;aspect-ratio:16/9;border-radius:5px;background:var(--fill);color:var(--onfill);display:flex;align-items:flex-end;padding:8px;font-size:10px;font-weight:600">${esc(n.name.replace(/\.\w+$/, ''))}</div>`;
  if (k === 'code' || k === 'md' || k === 'text' || k === 'json') { const t = document.createElement('div'); t.innerHTML = (SAMPLE[k] || SAMPLE.text)(n); return `<pre>${esc(t.textContent.trim().slice(0, 400))}</pre>`; }
  return `<span class="big">${icon(n, 44)}</span>`;
}
const gridFiles = () => sorted(nodeAt(X.s, X.path).children).filter((c) => !c.dir);
function grid() {
  const here = nodeAt(X.s, X.path);
  if (!isLoaded(X.s, X.path)) {
    const key = X.s + ':' + X.path.join('/');
    if (!X.pending.has(key)) { X.pending.add(key); list(X.s, X.path).then(() => { X.pending.delete(key); draw(); }); }
    return `<div class="scroll"><div class="loadline" style="top:0"></div><h3>Loading ${esc(here.name)}…</h3><div class="grid">${Array.from({ length: 8 }, () => `<div class="card sk"><div class="thumb"><span class="skel"></span></div><div class="cap"><span class="skel" style="width:70%"></span></div></div>`).join('')}</div></div>`;
  }
  if (!here.children.length) return `<div class="scroll"><div class="drop">${emptyFolder(here.name)}</div></div>`;
  const dirs = sorted(here.children).filter((c) => c.dir), F = gridFiles();
  return `<div class="scroll">${dirs.length ? `<h3>Folders</h3><div class="folders">${dirs.map((d) => `<button class="fold" data-dir="${esc(d.name)}">${icon(d, 20)}<span class="nm">${esc(d.name)}</span><small>${d.children.length}</small></button>`).join('')}</div>` : ''}
    ${F.length ? `<h3>Files</h3><div class="grid">${F.map((f) => `<button class="card ${X.sel === f.name ? 'on' : ''}" data-file="${esc(f.name)}"><div class="thumb">${thumb(f)}</div><div class="cap">${icon(f, 18)}<div><b>${esc(f.name)}</b><small>${fmtSize(f)} · ${fmtDate(f.mod, true)}</small></div></div></button>`).join('')}</div>` : ''}</div>`;
}
function results() {
  const hits = search(X.s, X.q);
  return `<div class="cols"><div class="col results last">${hits.length ? hits.map((h) => `<button class="row two ${X.sel === h.full ? 'on' : ''}" data-hit="${esc(h.full)}">${icon(h.node)}<span class="nm">${marked(h.node.name, h.idx.filter((j) => j >= h.full.length - h.node.name.length).map((j) => j - (h.full.length - h.node.name.length)))}<span class="sub">${esc(h.path.slice(0, -1).join(' / ') || src(X.s).root.name)}</span></span></button>`).join('') : noMatch(X.q)}</div></div>`;
}
function lightbox() {
  const F = gridFiles(), i = F.findIndex((f) => f.name === X.sel), n = F[i];
  if (!n) return '';
  return `<div class="lb" role="dialog" aria-label="${esc(n.name)}"><div class="bar">${icon(n, 18)}<b>${esc(n.name)}</b><span class="mu">${i + 1} of ${F.length}</span><button class="icb" data-act="unbox" aria-label="Close">${UI.close}</button></div>
    <div class="stagei"><button class="nav" data-step="-1" ${i <= 0 ? 'disabled' : ''} aria-label="Previous">${UI.back}</button><div class="shown"><div>${VISUAL.has(kindOf(n)) ? art(n.name, 640, 440) : (SAMPLE[kindOf(n)] || SAMPLE.text)(n)}</div></div><button class="nav" data-step="1" ${i >= F.length - 1 ? 'disabled' : ''} aria-label="Next">${UI.chev.replace('width="12" height="12"', 'width="15" height="15"')}</button></div></div>`;
}
function draw() {
  const fx = $('#fx'), s = src(X.s), cur = nodeAt(X.s, X.path);
  const selPath = X.q ? (X.sel ? X.sel.split('/') : null) : X.sel ? [...X.path, X.sel] : null;
  const file = selPath && nodeAt(X.s, selPath);
  let body;
  if (X.q) body = results();
  else if (view() === 'grid') body = grid();
  else body = `<div class="cols" id="cols">${Array.from({ length: X.path.length + 1 }, (_, i) => column(X.path.slice(0, i), i, i === X.path.length)).join('')}</div>`;
  const pane = file ? preview(X.s, selPath) : view() === 'columns' && cur && isLoaded(X.s, X.path) ? preview(X.s, X.path) : '';
  fx.className = `fx ${view()}${file ? ' file' : ''}`;
  fx.style.setProperty('--card', '168px');
  const count = cur && isLoaded(X.s, X.path) ? `${cur.children.length} items in ${esc(cur.name)}` : 'Loading…';
  fx.innerHTML = `<div class="top">
      ${sourceSwitch(X.s)}
      <button class="icb back" data-act="up" aria-label="Back">${UI.back}</button>
      ${crumbs(X.s, X.path, S.narrow ? 2 : 5)}
      <label class="search">${UI.search}<input id="q" placeholder="Search ${esc(s.name)}" value="${esc(X.q)}" autocomplete="off"></label>
      <div class="vt" role="radiogroup" aria-label="View"><button data-view="columns" class="${view() === 'columns' ? 'on' : ''}" title="Columns (G)" aria-checked="${view() === 'columns'}">${COLS}</button><button data-view="grid" class="${view() === 'grid' ? 'on' : ''}" title="Grid (G)" aria-checked="${view() === 'grid'}">${UI.grid}</button></div>
      ${s.wait ? `<button class="icb" data-act="reload" title="Fetch again">${UI.reload}</button>` : ''}
    </div>
    <div class="body">${body}${pane ? `<aside class="pane">${pane}</aside>` : ''}</div>
    <div class="foot"><span>${X.q ? 'Results across ' + esc(s.name) : count}</span><span class="keys"><kbd>G</kbd> view · <kbd>←</kbd> <kbd>→</kbd> move · <kbd>↑</kbd> <kbd>↓</kbd> pick · <kbd>/</kbd> search</span></div>
    ${X.box && view() === 'grid' ? lightbox() : ''}`;
  const c = $('#cols'); if (c) c.scrollLeft = c.scrollWidth;
  const q = $('#q'); q.oninput = () => { X.q = q.value; X.sel = null; draw(); const n = $('#q'); n.focus(); n.setSelectionRange(n.value.length, n.value.length); };
}
function onclick(e) {
  const t = e.target;
  const v = t.closest('[data-view]'); if (v) { X.view[X.s] = v.dataset.view; X.box = false; return draw(); }
  const srcb = t.closest('[data-src]'); if (srcb) { X.s = srcb.dataset.src; X.path = []; X.sel = null; X.q = ''; X.box = false; return draw(); }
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
  const d = t.closest('[data-dir]'); if (d) { X.path = [...X.path, d.dataset.dir]; X.sel = null; return draw(); }
  const f = t.closest('[data-file]'); if (f) { X.sel = f.dataset.file; if (e.detail === 2) X.box = true; return draw(); }
  const st = t.closest('[data-step]'); if (st) { const F = gridFiles(), i = F.findIndex((x) => x.name === X.sel) + +st.dataset.step; if (F[i]) X.sel = F[i].name; return draw(); }
  const a = t.closest('[data-act]');
  if (a && a.dataset.act === 'up') { if (X.sel) X.sel = null; else X.path = X.path.slice(0, -1); return draw(); }
  if (a && a.dataset.act === 'reload') { forget(X.s); return draw(); }
  if (a && a.dataset.act === 'clearq') { X.q = ''; return draw(); }
  if (a && a.dataset.act === 'unbox') { X.box = false; return draw(); }
  if (a && a.dataset.act === 'project' && view() === 'grid' && !X.q) { X.box = true; return draw(); }
  actions(e, X.s, X.q && X.sel ? X.sel.split('/') : X.sel ? [...X.path, X.sel] : X.path);
}
function onkey(e) {
  if (e.key === '/' && document.activeElement.id !== 'q') { e.preventDefault(); return $('#q').focus(); }
  if (document.activeElement.id === 'q') { if (e.key === 'Escape') { X.q = ''; draw(); } return; }
  if (e.key === 'g' || e.key === 'G') { X.view[X.s] = view() === 'grid' ? 'columns' : 'grid'; X.box = false; return draw(); }
  if (view() === 'grid') {
    const F = isLoaded(X.s, X.path) ? gridFiles() : [], i = F.findIndex((x) => x.name === X.sel);
    const step = (dv) => { const j = Math.max(0, Math.min(F.length - 1, (i < 0 ? -1 : i) + dv)); if (F[j]) { X.sel = F[j].name; draw(); } };
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { e.preventDefault(); step(1); }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { e.preventDefault(); step(-1); }
    if ((e.key === 'Enter' || e.key === ' ') && X.sel) { e.preventDefault(); X.box = !X.box; draw(); }
    if (e.key === 'Escape') { if (X.box) X.box = false; else X.sel = null; draw(); }
    if (e.key === 'Backspace' && X.path.length) { X.path = X.path.slice(0, -1); X.sel = null; draw(); }
    return;
  }
  const kids = (p) => (nodeAt(X.s, p) && isLoaded(X.s, p) ? sorted(nodeAt(X.s, p).children) : []);
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    const inLast = X.sel !== null || !X.path.length;
    const base = inLast ? X.path : X.path.slice(0, -1), L = kids(base); if (!L.length) return;
    const curName = inLast ? X.sel : X.path[X.path.length - 1];
    const i = Math.max(0, Math.min(L.length - 1, L.findIndex((c) => c.name === curName) + (e.key === 'ArrowDown' ? 1 : -1)));
    const n = L[i]; if (n.dir) { X.path = [...base, n.name]; X.sel = null; } else { X.path = base; X.sel = n.name; }
    draw();
  }
  if (e.key === 'ArrowRight') { const k = kids(X.path); if (!X.sel && k.length) { e.preventDefault(); const n = k[0]; if (n.dir) X.path = [...X.path, n.name]; else X.sel = n.name; draw(); } }
  if (e.key === 'ArrowLeft') { e.preventDefault(); if (X.sel) X.sel = null; else if (X.path.length) X.path = X.path.slice(0, -1); draw(); }
}
document.head.insertAdjacentHTML('beforeend', `<style>${STYLE}</style>`);
frame(META, draw);
$('#stage').addEventListener('click', onclick);
document.addEventListener('keydown', onkey);
