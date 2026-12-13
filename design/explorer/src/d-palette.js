/* D · Palette: the path is the search box. Type to jump anywhere, Tab into a folder, ⌫ to go up, @ to switch source. */
const RECENT = [['local', ['docs', 'CONCEPTS.md']], ['drive', ['Roadmap.gdoc']], ['remote', ['logs', 'server.log']], ['drive', ['Finance', 'Budget 2027.gsheet']], ['local', ['swim', 'store.py']]];
const X = { s: 'local', path: ['swim'], q: '', hi: 0, full: false, pending: new Set() };
const META = { letter: 'D', name: 'Palette, the path is the search',
  best: 'knowing what you want: “cnc” finds CONCEPTS.md in two keys, from anywhere, across folders. Fits any width, so the projector loses nothing. Feels like Swim’s quick bar (⌘K).',
  cost: 'browsing what you do not know is weaker: you see one list, never the tree. A large Drive or server needs an index kept on the server to search fast.',
  tryit: 'Try: type “cnc” or “inv”, <kbd>↑</kbd> <kbd>↓</kbd>, <kbd>Tab</kbd> into a folder, <kbd>⌫</kbd> on an empty box to go up, “@dr” to switch to Drive, <kbd>Esc</kbd> to clear.' };

const STYLE = `
.fx { padding: 0; }
.fx .bar { margin: 14px 14px 0; display: flex; flex-wrap: wrap; align-items: center; gap: 4px; min-height: 48px; padding: 6px 12px; border-radius: 14px; background: var(--tint); box-shadow: inset 0 0 0 1px transparent; transition: box-shadow .12s; position: relative; }
.fx .bar:focus-within { box-shadow: inset 0 0 0 1px var(--ac); }
.fx .bar .tok { display: flex; align-items: center; gap: 6px; min-height: 28px; padding: 0 8px; border-radius: 8px; color: var(--soft); font-size: 13.5px; }
.fx .bar .tok:hover { background: var(--bg); color: var(--fg); }
.fx .bar .tok.src { background: var(--bg); color: var(--fg); font-weight: 500; }
.fx .bar .slash { color: var(--faint); }
.fx .bar input { flex: 1 1 120px; min-width: 80px; border: 0; outline: none; background: transparent; font-size: 15px; padding: 6px 4px; }
.fx .bar .loadline { bottom: 0; border-radius: 0 0 14px 14px; }
.fx .hint { margin: 6px 18px 0; font-size: 11.5px; color: var(--mu); display: flex; flex-wrap: wrap; gap: 4px 14px; }
.fx .body { flex: 1 1 auto; min-height: 0; display: flex; gap: 0; margin-top: 10px; border-top: .5px solid var(--line); }
.fx .results { flex: 1 1 55%; min-width: 0; overflow: auto; padding: 6px 8px 14px; display: flex; flex-direction: column; }
.fx .results h4 { margin: 10px 8px 4px; font-size: 11.5px; font-weight: 500; color: var(--mu); display: flex; justify-content: space-between; }
.fx .it { display: flex; align-items: center; gap: 10px; min-height: 38px; padding: 0 10px; border-radius: 9px; text-align: left; color: var(--soft); width: 100%; flex: none; }
.fx .it .nm { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; }
.fx .it .nm b { font-weight: 400; color: var(--fg); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fx .it .nm small { font-size: 11px; color: var(--mu); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fx .it .meta { flex: none; font-size: 11.5px; color: var(--mu); text-align: right; font-variant-numeric: tabular-nums; }
.fx .it .key { flex: none; opacity: 0; }
.fx .it:hover { background: color-mix(in srgb, var(--tint) 60%, transparent); }
.fx .it.hi { background: var(--tint); }
.fx .it.hi .key { opacity: 1; }
.fx .it .srcic { color: var(--mu); display: flex; }
.fx .skelit { display: flex; align-items: center; gap: 10px; min-height: 38px; padding: 0 10px; }
.fx .pane { flex: 1 1 45%; min-width: 0; max-width: 380px; border-left: .5px solid var(--line); padding: 16px; overflow: auto; }
.fx .pane .pvbody { max-height: 300px; }
.fx .fullpv { position: absolute; inset: 0; z-index: 3; background: var(--bg); padding: 14px; overflow: auto; display: flex; flex-direction: column; gap: 10px; }
.fx .fullpv .backb { align-self: flex-start; display: flex; align-items: center; gap: 6px; min-height: 30px; padding: 0 10px 0 6px; border-radius: 8px; font-size: 12.5px; }
.fx .fullpv .backb:hover { background: var(--tint); }
.fx .icb { flex: none; width: 28px; height: 28px; border-radius: 7px; display: flex; align-items: center; justify-content: center; }
.fx .icb:hover { background: var(--bg); }
@container fx (max-width: 560px) {
  .fx .pane { display: none; }
  .fx .bar { margin: 10px 10px 0; }
  .fx .hint span:nth-child(n+3) { display: none; }
  .fx .it .meta .d { display: none; }
  .fx .bar .tok.src .sl { display: none; }
}`;

function ensure(s, path) {
  const key = s + ':' + path.join('/');
  if (isLoaded(s, path) || X.pending.has(key)) return false;
  X.pending.add(key); list(s, path).then(() => { X.pending.delete(key); draw(); });
  return true;
}
/* What the list shows: sources after "@"; else this folder, then matches here and below, then elsewhere; empty box: the folder and recents. */
function items() {
  const q = X.q.trim();
  if (q.startsWith('@')) {
    const m = SOURCES.map((s) => ({ s, m: fuzzy(q.slice(1), s.name + ' ' + s.where) })).filter((x) => !q.slice(1) || x.m);
    return [{ head: 'Switch source' }, ...m.map((x) => ({ source: x.s }))];
  }
  if (!isLoaded(X.s, X.path)) return null;
  const here = nodeAt(X.s, X.path);
  if (!q) {
    const kids = sorted(here.children).map((c) => ({ s: X.s, path: [...X.path, c.name], node: c }));
    const rec = RECENT.filter(([s, p]) => !(s === X.s && p.join('/').startsWith(X.path.join('/') + '/'))).map(([s, p]) => ({ s, path: p, node: nodeAt(s, p), recent: true }));
    return [{ head: `In ${here.name}`, count: kids.length }, ...(kids.length ? kids : [{ emptyHere: true }]), { head: 'Recent, every source' }, ...rec];
  }
  const hits = search(X.s, q);
  const pre = X.path.join('/');
  const inside = hits.filter((h) => !pre || h.full.startsWith(pre + '/')), out = hits.filter((h) => pre && !h.full.startsWith(pre + '/'));
  const row = (h) => ({ s: X.s, path: h.path, node: h.node, idx: h.idx, full: h.full });
  if (!inside.length && !out.length) return [{ nomatch: true }];
  return [...(inside.length ? [{ head: `In ${here.name} and below`, count: inside.length }, ...inside.slice(0, 12).map(row)] : []),
    ...(out.length ? [{ head: `Elsewhere in ${src(X.s).name}`, count: out.length }, ...out.slice(0, 8).map(row)] : [])];
}
const pickable = (L) => L.filter((x) => x.node || x.source);
function draw() {
  const fx = $('#fx'), s = src(X.s);
  const loading = !isLoaded(X.s, X.path); if (loading) ensure(X.s, X.path);
  const L = items(), P = L ? pickable(L) : [];
  X.hi = Math.max(0, Math.min(X.hi, P.length - 1));
  const cur = P[X.hi];
  let k = -1;
  const list = !L ? `<h4>Fetching ${esc(nodeAt(X.s, X.path).name)} from ${esc(s.name)}…</h4>${Array.from({ length: 6 }, (_, i) => `<div class="skelit"><span class="skel" style="width:18px;height:18px;border-radius:4px"></span><span class="skel" style="width:${30 + (i * 23) % 40}%"></span></div>`).join('')}`
    : L.map((x) => {
      if (x.head) return `<h4><span>${esc(x.head)}</span>${x.count != null ? `<span>${x.count}</span>` : ''}</h4>`;
      if (x.emptyHere) return emptyFolder(nodeAt(X.s, X.path).name);
      if (x.nomatch) return noMatch(X.q);
      k++;
      if (x.source) return `<button class="it ${k === X.hi ? 'hi' : ''}" data-k="${k}"><span class="srcic">${SRC_ICON[x.source.kind]}</span><span class="nm"><b>${esc(x.source.name)}</b><small>${esc(x.source.where)}</small></span><kbd class="key">↵</kbd></button>`;
      const n = x.node, base = x.full ? x.full.length - n.name.length : 0;
      const name = x.idx ? marked(n.name, x.idx.filter((j) => j >= base).map((j) => j - base)) : esc(n.name);
      const where = x.recent ? `${src(x.s).name} · ${x.path.slice(0, -1).join(' / ') || src(x.s).root.name}` : x.idx ? (x.path.slice(0, -1).join(' / ') || src(X.s).root.name) : '';
      return `<button class="it ${k === X.hi ? 'hi' : ''}" data-k="${k}">${icon(n, 18)}<span class="nm"><b>${name}</b>${where ? `<small>${esc(where)}</small>` : ''}</span><span class="meta">${n.dir || n.size ? fmtSize(n) + '<span class="d"> · ' : '<span class="d">'}${fmtDate(n.mod, true)}</span></span><kbd class="key">${n.dir ? 'Tab' : '↵'}</kbd></button>`;
    }).join('');
  const toks = [`<button class="tok src" data-crumb="0" title="${esc(s.where)}">${SRC_ICON[s.kind]}<span class="sl">${esc(s.name)}</span></button>`,
    ...X.path.map((p, i) => `<span class="slash">/</span><button class="tok" data-crumb="${i + 1}">${esc(p)}</button>`)];
  if (S.narrow && X.path.length > 2) toks.splice(1, X.path.length - 2, '<span class="slash">/</span><span class="tok">…</span>');
  const pv = cur && cur.node ? preview(cur.s, cur.path) : cur && cur.source ? `<div class="pv"><div class="pvhead"><span class="ic">${SRC_ICON[cur.source.kind]}</span><div><b>${esc(cur.source.name)}</b><div class="mu">${esc(cur.source.where)}</div></div></div><div class="pvbody"><div class="pvdir">${cur.source.root.children.length} items at the top. ${cur.source.wait ? 'Fetched when opened.' : 'On this computer.'}</div></div></div>` : '';
  fx.className = 'fx';
  fx.innerHTML = `<div class="bar">${toks.join('')}<span class="slash">/</span>
      <input id="q" placeholder="${X.path.length ? 'Jump to…' : 'Type a name, or @ for a source'}" value="${esc(X.q)}" autocomplete="off" spellcheck="false" aria-label="Path and search">
      ${s.wait ? `<button class="icb" data-act="reload" title="Fetch again">${UI.reload}</button>` : ''}${loading ? '<div class="loadline"></div>' : ''}</div>
    <div class="hint"><span><kbd>↑↓</kbd> pick</span><span><kbd>Tab</kbd> into folder</span><span><kbd>⌫</kbd> up</span><span><kbd>@</kbd> source</span><span><kbd>↵</kbd> open</span></div>
    <div class="body"><div class="results" id="res">${list}</div><aside class="pane">${pv}</aside></div>
    ${X.full && cur && cur.node && !cur.node.dir ? `<div class="fullpv"><button class="backb" data-act="unfull">${UI.back} Back to the list</button>${preview(cur.s, cur.path)}</div>` : ''}`;
  const q = $('#q');
  q.oninput = () => { X.q = q.value; X.hi = 0; draw(); };
  q.focus(); q.setSelectionRange(q.value.length, q.value.length);
  const h = fx.querySelector('.it.hi'); if (h) h.scrollIntoView({ block: 'nearest' });
}
function enter(x, tab = false) {
  if (!x) return;
  if (x.source) { X.s = x.source.id; X.path = []; X.q = ''; X.hi = 0; return draw(); }
  if (x.node.dir) { X.s = x.s; X.path = x.path; X.q = ''; X.hi = 0; return draw(); }
  if (tab) { X.s = x.s; X.path = x.path.slice(0, -1); X.q = ''; X.hi = 0; return draw(); }
  if (S.narrow) { X.full = true; return draw(); }
  toast(`${x.node.name} opened in the projector`);
}
function onclick(e) {
  const t = e.target;
  const cr = t.closest('[data-crumb]'); if (cr) { X.path = X.path.slice(0, +cr.dataset.crumb); X.q = +cr.dataset.crumb === 0 && !X.path.length ? '@' : ''; X.hi = 0; return draw(); }
  const it = t.closest('[data-k]');
  if (it) { const P = pickable(items() || []); const x = P[+it.dataset.k]; if (X.hi === +it.dataset.k || e.detail === 2 || x.source) return enter(x); X.hi = +it.dataset.k; return draw(); }
  const a = t.closest('[data-act]'); if (!a) return;
  if (a.dataset.act === 'reload') { forget(X.s); return draw(); }
  if (a.dataset.act === 'unfull') { X.full = false; return draw(); }
  if (a.dataset.act === 'clearq') { X.q = ''; return draw(); }
  const P = pickable(items() || []), x = P[X.hi];
  if (x && x.node) actions(e, x.s, x.path, () => enter(x));
}
function onkey(e) {
  if (!$('#fx').contains(document.activeElement) && document.activeElement !== document.body) return;
  const P = pickable(items() || []);
  if (e.key === 'ArrowDown') { e.preventDefault(); X.hi = Math.min(P.length - 1, X.hi + 1); return draw(); }
  if (e.key === 'ArrowUp') { e.preventDefault(); X.hi = Math.max(0, X.hi - 1); return draw(); }
  if (e.key === 'Enter') { e.preventDefault(); return enter(P[X.hi]); }
  if (e.key === 'Tab') { const x = P[X.hi]; if (x && (x.source || x.node)) { e.preventDefault(); return enter(x, true); } }
  if (e.key === 'Backspace' && !X.q && X.path.length) { e.preventDefault(); const was = X.path[X.path.length - 1]; X.path = X.path.slice(0, -1); X.hi = 0; draw(); const i = pickable(items() || []).findIndex((x) => x.node && x.node.name === was); X.hi = Math.max(0, i); return draw(); }
  if (e.key === 'Escape') { if (X.full) X.full = false; else X.q = ''; return draw(); }
}
document.head.insertAdjacentHTML('beforeend', `<style>${STYLE}</style>`);
frame(META, draw);
$('#stage').addEventListener('click', onclick);
document.addEventListener('keydown', onkey);
