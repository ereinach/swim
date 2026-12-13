/* C · Grid: folders as chips, files as cards with their thumbnail, a lightbox to flip through them. */
const X = { s: 'drive', path: ['Photos'], sel: 'Photos/Offsite 02.jpg', q: '', size: 'm', box: false, menu: false, pending: new Set() };
const META = { letter: 'C', name: 'Grid with thumbnails',
  best: 'Drive, photos, scans, slides: you recognise a file by its look before its name. Friendly to the mouse and to touch (the phone), and a lightbox to flip through a folder.',
  cost: 'the least dense: a folder of 300 code files is a wall of identical cards. Thumbnails must be fetched (Drive gives them, a remote server must make them), so it is the slowest to fill.',
  tryit: 'Try: a card, then double click or <kbd>Enter</kbd> (lightbox, <kbd>←</kbd> <kbd>→</kbd> to flip), the source chip, <b>Shared with me</b> (empty), the size switch, then Narrow.' };

const STYLE = `
.fx .top { display: flex; align-items: center; gap: 10px; padding: 12px 14px 8px; flex-wrap: wrap; }
.fx .srcchip { display: flex; align-items: center; gap: 8px; min-height: 34px; padding: 0 12px 0 10px; border-radius: 999px; border: .5px solid var(--frame); color: var(--fg); font-weight: 500; font-size: 13px; position: relative; }
.fx .srcchip small { color: var(--mu); font-weight: 300; }
.fx .menu { position: absolute; top: 52px; left: 14px; z-index: 5; min-width: 260px; padding: 6px; border-radius: 12px; background: var(--bg); border: .5px solid var(--frame); box-shadow: 0 14px 40px rgb(0 0 0 / .2); display: flex; flex-direction: column; }
.fx .menu button { display: flex; align-items: center; gap: 10px; min-height: 40px; padding: 0 10px; border-radius: 8px; text-align: left; color: var(--soft); }
.fx .menu button:hover { background: var(--tint); color: var(--fg); }
.fx .menu button.on { color: var(--fg); font-weight: 500; }
.fx .menu button small { display: block; color: var(--mu); font-weight: 300; font-size: 11.5px; }
.fx .menu hr { border: 0; border-top: .5px solid var(--line); margin: 4px 0; }
.fx .top .search { flex: 1 1 180px; max-width: 320px; margin-left: auto; }
.fx .seg { display: inline-flex; padding: 2px; border-radius: 9px; background: var(--tint); }
.fx .seg button { min-height: 28px; padding: 0 9px; border-radius: 7px; font-size: 12px; }
.fx .seg button.on { background: var(--bg); color: var(--fg); font-weight: 500; }
.fx .title { padding: 4px 16px 10px; display: flex; flex-direction: column; gap: 2px; }
.fx .title h2 { margin: 0; font-size: 22px; font-weight: 500; letter-spacing: -.02em; display: flex; align-items: center; gap: 10px; }
.fx .title h2 button { color: var(--mu); display: flex; }
.fx .title .crumbs { margin-left: -6px; font-size: 12px; }
.fx .body { flex: 1 1 auto; min-height: 0; display: flex; }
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
.fx .side { flex: 0 0 290px; min-width: 0; border-left: .5px solid var(--line); padding: 16px; overflow: auto; }
.fx .side .x { display: none; }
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
.fx .icb { width: 32px; height: 32px; border-radius: 8px; display: flex; align-items: center; justify-content: center; }
.fx .icb:hover { background: var(--tint); }
@container fx (max-width: 560px) {
  .fx .top .search { flex: 1 1 100%; max-width: none; order: 3; }
  .fx .seg.sizes { display: none; }
  .fx .grid { --card: 140px !important; gap: 8px; }
  .fx .folders { grid-template-columns: 1fr 1fr; }
  .fx .side { position: absolute; left: 0; right: 0; bottom: 0; max-height: 62%; z-index: 4; background: var(--bg); border: 0; border-top: .5px solid var(--frame); border-radius: 16px 16px 0 0; box-shadow: 0 -10px 30px rgb(0 0 0 / .18); }
  .fx .side .x { display: flex; position: absolute; top: 8px; right: 8px; }
  .fx .side .pvbody { display: none; }
  .fx .title h2 { font-size: 18px; }
}`;

const CARD = { s: '120px', m: '168px', l: '240px' };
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
const files = () => {
  if (X.q) return search(X.s, X.q).filter((h) => !h.node.dir);
  return sorted(nodeAt(X.s, X.path).children).filter((c) => !c.dir).map((c) => ({ node: c, path: [...X.path, c.name] }));
};
function draw() {
  const fx = $('#fx'), s = src(X.s), here = nodeAt(X.s, X.path), loaded = isLoaded(X.s, X.path);
  if (!loaded) { const key = X.s + ':' + X.path.join('/'); if (!X.pending.has(key)) { X.pending.add(key); list(X.s, X.path).then(() => { X.pending.delete(key); draw(); }); } }
  const dirs = loaded && !X.q ? sorted(here.children).filter((c) => c.dir) : X.q ? search(X.s, X.q).filter((h) => h.node.dir).map((h) => h.node) : [];
  const F = loaded ? files() : [];
  const card = (f) => `<button class="card ${X.sel === f.path.join('/') ? 'on' : ''}" data-file="${esc(f.path.join('/'))}"><div class="thumb">${thumb(f.node)}</div>
    <div class="cap">${icon(f.node, 18)}<div><b>${esc(f.node.name)}</b><small>${fmtSize(f.node)} · ${fmtDate(f.node.mod, true)}</small></div></div></button>`;
  let content;
  if (!loaded) content = `<h3>Loading ${esc(here.name)}…</h3><div class="grid">${Array.from({ length: 8 }, () => `<div class="card sk"><div class="thumb"><span class="skel"></span></div><div class="cap"><span class="skel" style="width:70%"></span></div></div>`).join('')}</div>`;
  else if (X.q && !dirs.length && !F.length) content = noMatch(X.q);
  else if (!here.children.length && !X.q) content = `<div class="drop">${emptyFolder(here.name)}</div>`;
  else content = (dirs.length ? `<h3>Folders</h3><div class="folders">${dirs.map((d) => `<button class="fold" data-dir="${esc(d.name)}">${icon(d, 20)}<span class="nm">${esc(d.name)}</span><small>${d.children.length}</small></button>`).join('')}</div>` : '')
    + (F.length ? `<h3>Files</h3><div class="grid">${F.map(card).join('')}</div>` : '');
  const selPath = X.sel ? X.sel.split('/') : null, selNode = selPath && nodeAt(X.s, selPath);
  const i = F.findIndex((f) => f.path.join('/') === X.sel);
  fx.className = 'fx';
  fx.style.setProperty('--card', CARD[X.size]);
  fx.innerHTML = `<div class="top">
      <button class="srcchip" data-act="menu" aria-haspopup="menu">${SRC_ICON[s.kind]}${esc(s.name)} <small>${esc(s.where)}</small>${UI.down}</button>
      <label class="search">${UI.search}<input id="q" placeholder="Search ${esc(s.name)}" value="${esc(X.q)}" autocomplete="off"></label>
      <div class="seg sizes" title="Card size">${['s', 'm', 'l'].map((z) => `<button data-size="${z}" class="${X.size === z ? 'on' : ''}">${z.toUpperCase()}</button>`).join('')}</div>
      ${s.wait ? `<button class="icb" data-act="reload" title="Fetch again">${UI.reload}</button>` : ''}
    </div>
    ${X.menu ? `<div class="menu" role="menu">${SOURCES.map((o) => `<button class="${o.id === X.s ? 'on' : ''}" data-src="${o.id}">${SRC_ICON[o.kind]}<span>${esc(o.name)}<small>${esc(o.where)}</small></span></button>`).join('')}<hr><button data-act="connect">+ <span>Connect another<small>A Drive, a server, a folder</small></span></button></div>` : ''}
    <div class="title">${X.q ? `<h2>Results for “${esc(X.q)}”</h2>` : `${X.path.length ? crumbs(X.s, X.path.slice(0, -1), 4) : ''}<h2>${X.path.length ? `<button data-act="up" aria-label="Up">${UI.back}</button>` : ''}${esc(here.name)}</h2>`}</div>
    <div class="body"><div class="scroll">${content}</div>
      ${selNode ? `<aside class="side"><button class="icb x" data-act="unsel" aria-label="Close">${UI.close}</button>${preview(X.s, selPath)}</aside>` : ''}</div>
    ${X.box && selNode ? `<div class="lb" role="dialog" aria-label="${esc(selNode.name)}"><div class="bar">${icon(selNode, 18)}<b>${esc(selNode.name)}</b><span class="mu">${i + 1} of ${F.length}</span><button class="icb" data-act="unbox" aria-label="Close">${UI.close}</button></div>
      <div class="stagei"><button class="nav" data-step="-1" ${i <= 0 ? 'disabled' : ''} aria-label="Previous">${UI.back}</button><div class="shown"><div>${VISUAL.has(kindOf(selNode)) ? art(selNode.name, 640, 440) : (SAMPLE[kindOf(selNode)] || SAMPLE.text)(selNode)}</div></div><button class="nav" data-step="1" ${i >= F.length - 1 ? 'disabled' : ''} aria-label="Next">${UI.chev.replace('width="12" height="12"', 'width="15" height="15"')}</button></div></div>` : ''}`;
  const q = $('#q'); q.oninput = () => { X.q = q.value; draw(); const n = $('#q'); n.focus(); n.setSelectionRange(n.value.length, n.value.length); };
}
function go(path) { X.path = path; X.sel = null; X.q = ''; X.box = false; draw(); }
function onclick(e) {
  const t = e.target;
  const a = t.closest('[data-act]');
  if (!t.closest('.menu') && !(a && a.dataset.act === 'menu')) X.menu = false;
  const sb = t.closest('[data-src]'); if (sb) { X.s = sb.dataset.src; X.menu = false; return go([]); }
  const cr = t.closest('[data-crumb]'); if (cr) return go(X.path.slice(0, +cr.dataset.crumb));
  const d = t.closest('[data-dir]');
  if (d) { if (X.q) { const h = search(X.s, X.q).find((r) => r.node.name === d.dataset.dir && r.node.dir); return go(h.path); } return go([...X.path, d.dataset.dir]); }
  const f = t.closest('[data-file]'); if (f) { X.sel = f.dataset.file; if (e.detail === 2) X.box = true; return draw(); }
  const st = t.closest('[data-step]'); if (st) { const F = files(), i = F.findIndex((x) => x.path.join('/') === X.sel) + +st.dataset.step; if (F[i]) X.sel = F[i].path.join('/'); return draw(); }
  const z = t.closest('[data-size]'); if (z) { X.size = z.dataset.size; return draw(); }
  if (!a) return draw();
  const act = a.dataset.act;
  if (act === 'menu') { X.menu = !X.menu; return draw(); }
  if (act === 'connect') { X.menu = false; toast('Opens Settings → Access'); return draw(); }
  if (act === 'up') return go(X.path.slice(0, -1));
  if (act === 'reload') { forget(X.s); return draw(); }
  if (act === 'unsel') { X.sel = null; return draw(); }
  if (act === 'unbox') { X.box = false; return draw(); }
  if (act === 'clearq') { X.q = ''; return draw(); }
  if (act === 'project' || act === 'open') { const n = X.sel && nodeAt(X.s, X.sel.split('/')); if (n && !n.dir && act === 'project') { X.box = true; return draw(); } }
  actions(e, X.s, X.sel ? X.sel.split('/') : X.path);
}
function onkey(e) {
  if (document.activeElement && document.activeElement.id === 'q') { if (e.key === 'Escape') { X.q = ''; draw(); } return; }
  const F = isLoaded(X.s, X.path) ? files() : [], i = F.findIndex((x) => x.path.join('/') === X.sel);
  const step = (dv) => { const j = Math.max(0, Math.min(F.length - 1, (i < 0 ? -1 : i) + dv)); if (F[j]) { X.sel = F[j].path.join('/'); draw(); } };
  if (e.key === 'ArrowRight') { e.preventDefault(); step(1); }
  if (e.key === 'ArrowLeft') { e.preventDefault(); step(-1); }
  if (e.key === 'Enter' && X.sel) { X.box = true; draw(); }
  if (e.key === ' ' && X.sel) { e.preventDefault(); X.box = !X.box; draw(); }
  if (e.key === 'Escape') { if (X.box) X.box = false; else if (X.menu) X.menu = false; else X.sel = null; draw(); }
  if (e.key === '/') { e.preventDefault(); $('#q').focus(); }
}
document.head.insertAdjacentHTML('beforeend', `<style>${STYLE}</style>`);
frame(META, draw);
$('#stage').addEventListener('click', onclick);
document.addEventListener('keydown', onkey);
