/* B · Tree and list: a folder tree beside a dense, sortable table; every move has a key. */
const X = { s: 'local', path: ['swim'], open: new Set(['local:', 'local:swim']), cur: 0, sort: ['name', 1], q: '', look: false, drawer: false, pending: new Set() };
const META = { letter: 'B', name: 'Tree and list, keyboard first',
  best: 'many files and fast hands: sort by size or date, filter as you type, Space to peek, never touch the mouse. The closest to an IDE or a server shell.',
  cost: 'dense and plain: no thumbnails, so photos and Drive read worse. Narrow, the tree folds into a drawer and only name and date stay.',
  tryit: 'Try: <kbd>↑</kbd> <kbd>↓</kbd>, <kbd>→</kbd> or <kbd>Enter</kbd> to open, <kbd>←</kbd> to go up, <kbd>Space</kbd> to peek, <kbd>/</kbd> to filter, <kbd>1</kbd> <kbd>2</kbd> <kbd>3</kbd> for the source, a column header to sort.' };

const STYLE = `
.fx .top { display: flex; align-items: center; gap: 8px; padding: 8px 10px; border-bottom: .5px solid var(--line); }
.fx .top .crumbs { flex: 1 1 auto; }
.fx .top .search { flex: 0 1 240px; min-height: 28px; }
.fx .top .search kbd { flex: none; }
.fx .icb { flex: none; width: 28px; height: 28px; border-radius: 7px; display: flex; align-items: center; justify-content: center; }
.fx .icb:hover, .fx .icb.on { background: var(--tint); color: var(--fg); }
.fx .srcs button { min-height: 26px; }
.fx .body { flex: 1 1 auto; min-height: 0; display: flex; position: relative; }
.fx .tree { flex: 0 0 210px; overflow: auto; border-right: .5px solid var(--line); padding: 6px 0; }
.fx .ti { display: flex; align-items: center; gap: 4px; width: 100%; min-height: 24px; padding-right: 8px; font-size: 12.5px; color: var(--soft); text-align: left; white-space: nowrap; }
.fx .ti:hover { background: var(--tint); color: var(--fg); }
.fx .ti.on { background: var(--tint); color: var(--fg); font-weight: 500; box-shadow: inset 2px 0 var(--ac); }
.fx .ti .ar { flex: none; width: 14px; display: flex; justify-content: center; color: var(--mu); transition: transform .12s; }
.fx .ti .ar.open { transform: rotate(90deg); }
.fx .ti .nm { overflow: hidden; text-overflow: ellipsis; }
.fx .ti .skel { width: 60px; margin-left: 4px; }
.fx .main { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; position: relative; }
.fx table { width: 100%; border-collapse: collapse; table-layout: fixed; font-size: 12.5px; }
.fx .tablebox { flex: 1 1 auto; overflow: auto; outline: none; }
.fx th { position: sticky; top: 0; background: var(--bg); text-align: left; font-weight: 500; font-size: 11.5px; color: var(--mu); padding: 0; border-bottom: .5px solid var(--line); z-index: 1; }
.fx th button { width: 100%; min-height: 28px; padding: 0 10px; text-align: inherit; font-weight: 500; display: flex; align-items: center; gap: 4px; }
.fx th.r button { justify-content: flex-end; }
.fx th .dir { font-size: 9px; color: var(--ac); }
.fx td { padding: 0 10px; height: 26px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; color: var(--soft); }
.fx td.r { text-align: right; font-variant-numeric: tabular-nums; }
.fx td.name { color: var(--fg); }
.fx td.name > span { display: flex; align-items: center; gap: 8px; min-width: 0; }
.fx td.name .nm { overflow: hidden; text-overflow: ellipsis; }
.fx td.name .in { color: var(--mu); font-size: 11px; margin-left: 4px; }
.fx tr.row { cursor: default; }
.fx tr.row:hover td { background: color-mix(in srgb, var(--tint) 55%, transparent); }
.fx tr.row.cur td { background: var(--tint); }
.fx tr.row.cur td:first-child { box-shadow: inset 2px 0 var(--ac); }
.fx .tablebox:focus-within tr.row.cur td, .fx .tablebox:focus tr.row.cur td { background: color-mix(in srgb, var(--ac) 18%, var(--bg)); }
.fx col.size { width: 84px; } .fx col.date { width: 130px; } .fx col.kind { width: 110px; }
.fx .skelrow { display: flex; align-items: center; gap: 8px; height: 26px; padding: 0 10px; }
.fx .foot { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 5px 10px; border-top: .5px solid var(--line); font-size: 11.5px; color: var(--mu); white-space: nowrap; overflow: hidden; }
.fx .foot .keys { display: flex; gap: 12px; overflow: hidden; }
.fx .look { position: absolute; inset: 14px; z-index: 3; display: flex; flex-direction: column; border-radius: 12px; background: var(--bg); border: .5px solid var(--frame); box-shadow: 0 16px 48px rgb(0 0 0 / .22); padding: 16px; overflow: auto; }
.fx .look .x { position: absolute; top: 10px; right: 10px; }
.fx .look .pvbody { max-width: 560px; }
.fx .drawerbtn { display: none; }
@container fx (max-width: 560px) {
  .fx .top { flex-wrap: wrap; }
  .fx .top .search { flex: 1 1 100%; order: 3; }
  .fx .drawerbtn { display: flex; }
  .fx .tree { position: absolute; inset: 0 auto 0 0; width: 78%; z-index: 2; background: var(--bg); transform: translateX(-102%); transition: transform .18s; }
  .fx.drawer .tree { box-shadow: 8px 0 28px rgb(0 0 0 / .18); }
  .fx.drawer .tree { transform: none; }
  .fx col.size, .fx col.kind, .fx th.size, .fx th.kind, .fx td.size, .fx td.kind { display: none; }
  .fx col.date { width: 64px; }
  .fx .foot .keys span:nth-child(n+3) { display: none; }
  .fx .look { inset: 6px; }
}`;

const SORTS = { name: (a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }), size: (a, b) => (a.size || 0) - (b.size || 0), date: (a, b) => a.mod - b.mod, kind: (a, b) => KIND_NAME[kindOf(a)].localeCompare(KIND_NAME[kindOf(b)]) };
function rows() {
  if (X.q) return search(X.s, X.q, X.path).map((h) => ({ node: h.node, path: h.path, idx: h.idx, full: h.full }));
  const n = nodeAt(X.s, X.path);
  const [k, d] = X.sort;
  return [...n.children].sort((a, b) => (b.dir - a.dir) || SORTS[k](a, b) * d || SORTS.name(a, b)).map((c) => ({ node: c, path: [...X.path, c.name] }));
}
function ensure(path) {
  const key = X.s + ':' + path.join('/');
  if (isLoaded(X.s, path) || X.pending.has(key)) return;
  X.pending.add(key); list(X.s, path).then(() => { X.pending.delete(key); draw(); });
}
function tree() {
  const out = [];
  const go = (n, path, depth) => {
    const key = X.s + ':' + path.join('/'), open = X.open.has(key), here = path.join('/') === X.path.join('/');
    out.push(`<button class="ti ${here ? 'on' : ''}" data-tree="${esc(path.join('/'))}" style="padding-left:${6 + depth * 14}px"><span class="ar ${open ? 'open' : ''}" data-tog="${esc(path.join('/'))}">${n.children.some((c) => c.dir) || !isLoaded(X.s, path) ? UI.chev : ''}</span>${icon(n, 15)}<span class="nm">${esc(n.name)}</span></button>`);
    if (!open) return;
    if (!isLoaded(X.s, path)) { ensure(path); out.push(`<div class="ti" style="padding-left:${26 + depth * 14}px"><span class="skel"></span></div>`); return; }
    for (const c of sorted(n.children)) if (c.dir) go(c, [...path, c.name], depth + 1);
  };
  go(src(X.s).root, [], 0);
  return out.join('');
}
function draw() {
  const fx = $('#fx'), s = src(X.s), here = nodeAt(X.s, X.path), loaded = isLoaded(X.s, X.path);
  if (!loaded) ensure(X.path);
  const R = loaded ? rows() : [];
  X.cur = Math.max(0, Math.min(X.cur, R.length - 1));
  const head = (key, label, cls = '') => `<th class="${key} ${cls}"><button data-sort="${key}">${label}${X.sort[0] === key ? `<span class="dir">${X.sort[1] > 0 ? '▲' : '▼'}</span>` : ''}</button></th>`;
  const table = !loaded ? `<div class="loadline" style="top:0"></div>${loadingRows(9, 'skelrow')}`
    : !R.length ? (X.q ? noMatch(X.q) : emptyFolder(here.name))
    : `<table><colgroup><col><col class="size"><col class="date"><col class="kind"></colgroup>
      <thead><tr>${head('name', 'Name')}${head('size', 'Size', 'r')}${head('date', 'Modified')}${head('kind', 'Kind')}</tr></thead>
      <tbody>${R.map((r, i) => `<tr class="row ${i === X.cur ? 'cur' : ''}" data-i="${i}">
        <td class="name"><span>${icon(r.node, 15)}<span class="nm">${r.idx ? marked(r.node.name, r.idx.filter((j) => j >= r.full.length - r.node.name.length).map((j) => j - (r.full.length - r.node.name.length))) : esc(r.node.name)}</span>${r.idx && r.path.length > X.path.length + 1 ? `<span class="in">${esc(r.path.slice(X.path.length, -1).join('/'))}</span>` : ''}</span></td>
        <td class="r size">${r.node.dir ? '' : fmtSize(r.node)}</td><td class="date">${fmtDate(r.node.mod, S.narrow)}</td><td class="kind">${KIND_NAME[kindOf(r.node)]}</td></tr>`).join('')}</tbody></table>`;
  const curRow = R[X.cur];
  fx.className = 'fx' + (X.drawer ? ' drawer' : '');
  fx.innerHTML = `<div class="top">
      <button class="icb drawerbtn ${X.drawer ? 'on' : ''}" data-act="drawer" title="Folders (t)">${UI.tree}</button>
      ${sourceSwitch(X.s)}
      ${crumbs(X.s, X.path, S.narrow ? 2 : 5)}
      <label class="search">${UI.search}<input id="q" placeholder="Filter ${esc(here.name)} and below" value="${esc(X.q)}" autocomplete="off"><kbd>/</kbd></label>
      ${s.wait ? `<button class="icb" data-act="reload" title="Fetch again (r)">${UI.reload}</button>` : ''}
    </div>
    <div class="body"><nav class="tree" aria-label="Folders">${tree()}</nav>
      <div class="main"><div class="tablebox" id="tb" tabindex="0">${table}</div>
      ${X.look && curRow ? `<div class="look" role="dialog" aria-label="Quick look"><button class="icb x" data-act="unlook" title="Close (Space)">${UI.close}</button>${preview(X.s, curRow.path)}</div>` : ''}</div></div>
    <div class="foot"><span>${loaded ? `${R.length} ${X.q ? 'matches' : 'items'}${curRow && !curRow.node.dir ? ' · ' + esc(curRow.node.name) + ' ' + fmtSize(curRow.node) : ''}` : 'Fetching from ' + esc(s.name) + '…'}</span>
      <span class="keys"><span><kbd>↑↓</kbd> move</span><span><kbd>→</kbd> open</span><span><kbd>←</kbd> up</span><span><kbd>Space</kbd> peek</span><span><kbd>1</kbd><kbd>2</kbd><kbd>3</kbd> source</span></span></div>`;
  const q = $('#q'); q.oninput = () => { X.q = q.value; X.cur = 0; draw(); const n = $('#q'); n.focus(); n.setSelectionRange(n.value.length, n.value.length); };
  const cur = fx.querySelector('tr.cur'); if (cur) cur.scrollIntoView({ block: 'nearest' });
}
function go(path) { X.path = path; X.cur = 0; X.q = ''; X.look = false; for (let i = 0; i <= path.length; i++) X.open.add(X.s + ':' + path.slice(0, i).join('/')); draw(); $('#tb') && $('#tb').focus(); }
function openRow(r) { if (!r) return; if (r.node.dir) go(r.path); else { X.look = true; draw(); } }
function onclick(e) {
  const t = e.target;
  const sb = t.closest('[data-src]'); if (sb) { X.s = sb.dataset.src; X.open.add(X.s + ':'); return go([]); }
  const cr = t.closest('[data-crumb]'); if (cr) return go(X.path.slice(0, +cr.dataset.crumb));
  const tog = t.closest('[data-tog]');
  if (tog && tog.innerHTML) { const k = X.s + ':' + tog.dataset.tog; X.open.has(k) ? X.open.delete(k) : X.open.add(k); return draw(); }
  const ti = t.closest('[data-tree]'); if (ti) { X.drawer = false; return go(ti.dataset.tree ? ti.dataset.tree.split('/') : []); }
  const so = t.closest('[data-sort]'); if (so) { const k = so.dataset.sort; X.sort = [k, X.sort[0] === k ? -X.sort[1] : k === 'name' ? 1 : -1]; return draw(); }
  const tr = t.closest('tr.row');
  if (tr) { X.cur = +tr.dataset.i; if (e.detail === 2) return openRow(rows()[X.cur]); draw(); return $('#tb').focus(); }
  const a = t.closest('[data-act]'); if (!a) return;
  if (a.dataset.act === 'drawer') { X.drawer = !X.drawer; return draw(); }
  if (a.dataset.act === 'reload') { forget(X.s); return draw(); }
  if (a.dataset.act === 'unlook') { X.look = false; return draw(); }
  if (a.dataset.act === 'clearq') { X.q = ''; return draw(); }
  const r = rows()[X.cur]; actions(e, X.s, r ? r.path : X.path, () => openRow(r));
}
function onkey(e) {
  const typing = document.activeElement && document.activeElement.id === 'q';
  if (typing) {
    if (e.key === 'Escape') { X.q = ''; draw(); $('#tb').focus(); }
    if (e.key === 'ArrowDown' || e.key === 'Enter') { e.preventDefault(); $('#tb').focus(); if (e.key === 'Enter') openRow(rows()[X.cur]); }
    return;
  }
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const R = isLoaded(X.s, X.path) ? rows() : [];
  const k = e.key;
  if (k === '/') { e.preventDefault(); return $('#q').focus(); }
  if (k === 'ArrowDown' || k === 'j') { e.preventDefault(); X.cur = Math.min(R.length - 1, X.cur + 1); return draw(); }
  if (k === 'ArrowUp' || k === 'k') { e.preventDefault(); X.cur = Math.max(0, X.cur - 1); return draw(); }
  if (k === 'ArrowRight' || k === 'Enter' || k === 'l') { e.preventDefault(); return openRow(R[X.cur]); }
  if (k === 'ArrowLeft' || k === 'Backspace' || k === 'h') {
    e.preventDefault(); if (X.look) { X.look = false; return draw(); }
    if (X.q) { X.q = ''; return draw(); }
    if (!X.path.length) return; const was = X.path[X.path.length - 1]; go(X.path.slice(0, -1)); X.cur = Math.max(0, rows().findIndex((r) => r.node.name === was)); return draw();
  }
  if (k === ' ') { e.preventDefault(); X.look = !X.look; return draw(); }
  if (k === 'Escape') { X.look = false; X.drawer = false; return draw(); }
  if (k === 't') { X.drawer = !X.drawer; return draw(); }
  if (k === 'r' && src(X.s).wait) { forget(X.s); return draw(); }
  if (['1', '2', '3'].includes(k)) { X.s = SOURCES[+k - 1].id; X.open.add(X.s + ':'); return go([]); }
}
document.head.insertAdjacentHTML('beforeend', `<style>${STYLE}</style>`);
frame(META, draw);
$('#stage').addEventListener('click', onclick);
document.addEventListener('keydown', onkey);
