/* The explorer: one component wherever files are browsed (design/explorer/e-explorer.html). Two views of the same folder,
   switched by a toggle or G: columns (each folder of the path side by side, Finder's) and a grid (folders as chips, files
   as cards with their thumbnail, a lightbox for images). Both keep the same path, selection and preview pane. Its layout
   follows its own width (a container query), so one component fits a modal, Settings and the projector's side pane.
   What it browses is a source, one entry of XSOURCES: list a folder, peek at an entry, an image's address, make a folder.
   `disk` is the machine Swim runs on (explorer.py); a Drive is another entry. The view is kept per source.
   explorer(host, opts) mounts one; explorerPick(start) is the folder picker, which answers a path or null. */

const XSOURCES = {
  disk: {
    name: () => (S.host && S.host.local === false ? 'Server' : 'This computer'),
    icon: () => (S.host && S.host.local === false ? 'server' : 'computer'),
    list: (path, o = {}) => api(`/folders?path=${encodeURIComponent(path)}${o.hidden ? '&hidden=1' : ''}`),
    peek: (path) => api(`/folders/peek?path=${encodeURIComponent(path)}`),
    image: (path) => `/api/folders/image?path=${encodeURIComponent(path)}`,
    mkdir: (path, name) => api('/folders', 'POST', { path, name }).then((r) => r.path),
  },
};

/* ------------------------------------------------------------ helpers with no page (tests/desktop/explorer.test.js) */
const xSep = (p) => (/^[A-Za-z]:\\/.test(p) || (p.includes('\\') && !p.includes('/')) ? '\\' : '/');
const xRoot = (p) => (xSep(p) === '\\' ? p.slice(0, 3) : '/');
const xJoin = (a, b) => (a.endsWith(xSep(a)) ? a : a + xSep(a)) + b;
const xBase = (p) => { const s = xSep(p), t = p.length > xRoot(p).length && p.endsWith(s) ? p.slice(0, -1) : p; return t === xRoot(p) ? t : t.slice(t.lastIndexOf(s) + 1); };
/* The folders from `anchor` down to `path`, both included; from the root when `path` is not under `anchor`. */
function xChain(anchor, path) {
  const s = xSep(path), root = xRoot(path);
  const strip = (p) => (p.length > root.length && p.endsWith(s) ? p.slice(0, -1) : p);
  path = strip(path); anchor = strip(anchor || root);
  if (path !== anchor && !path.startsWith(anchor === root ? root : anchor + s)) anchor = root;
  const out = [anchor];
  const rest = path.slice(anchor.length).split(s).filter(Boolean);
  for (const part of rest) out.push(xJoin(out[out.length - 1], part));
  return out;
}
/* Letters of the query in order; a run and a word's start weigh more. Answers the score and the letters' places, or null. */
function xFuzzy(q, text) {
  q = q.toLowerCase(); const t = text.toLowerCase(); let i = 0, score = 0, last = -2; const at = [];
  for (let j = 0; j < t.length && i < q.length; j++) {
    if (t[j] !== q[i]) continue;
    score += 1 + (j === last + 1 ? 3 : 0) + (j === 0 || /[\s._-]/.test(t[j - 1]) ? 4 : 0);
    at.push(j); last = j; i++;
  }
  return i < q.length ? null : { score: score - t.length * 0.01, at };
}
/* A typed path rather than a filter: it starts at the root, the home or a drive. */
const xIsPath = (q) => /^(\/|~(\/|$)|[A-Za-z]:\\)/.test(q.trim());
function xSize(n) {
  if (n == null) return '';
  const u = ['B', 'KB', 'MB', 'GB', 'TB']; let v = n, i = 0; while (v >= 1000 && i < 4) { v /= 1000; i++; }
  return `${v < 10 && i ? v.toFixed(1) : Math.round(v)} ${u[i]}`;
}
function xDate(sec, now = Date.now(), short = false) {
  if (!sec) return '';
  const d = new Date(sec * 1000), day = (x) => new Date(x).setHours(0, 0, 0, 0);
  const days = Math.round((day(now) - day(d)) / 864e5), hm = d.toTimeString().slice(0, 5);
  if (days === 0) return short ? hm : `Today ${hm}`;
  if (days === 1) return short ? 'Yesterday' : `Yesterday ${hm}`;
  if (days > 1 && days < 7) return d.toLocaleDateString('en', { weekday: 'long' });
  return d.toLocaleDateString('en', { month: 'short', day: 'numeric', ...(d.getFullYear() !== new Date(now).getFullYear() ? { year: 'numeric' } : {}) });
}
const XEXT = { md: 'doc', txt: 'doc', rtf: 'doc', doc: 'doc', docx: 'doc', pages: 'doc', pdf: 'pdf',
  py: 'code', js: 'code', mjs: 'code', ts: 'code', tsx: 'code', jsx: 'code', css: 'code', html: 'code', sh: 'code', rb: 'code', go: 'code', rs: 'code', java: 'code', c: 'code', h: 'code', swift: 'code', yml: 'code', yaml: 'code', toml: 'code', json: 'code', xml: 'code',
  png: 'image', jpg: 'image', jpeg: 'image', gif: 'image', webp: 'image', svg: 'image', avif: 'image', bmp: 'image', ico: 'image', heic: 'image',
  csv: 'sheet', tsv: 'sheet', xls: 'sheet', xlsx: 'sheet', numbers: 'sheet', key: 'slides', ppt: 'slides', pptx: 'slides',
  mp4: 'video', mov: 'video', webm: 'video', mkv: 'video', mp3: 'audio', wav: 'audio', m4a: 'audio', flac: 'audio',
  zip: 'archive', gz: 'archive', tgz: 'archive', tar: 'archive', '7z': 'archive', rar: 'archive', dmg: 'archive' };
const xExt = (name) => { const i = name.lastIndexOf('.'); return i > 0 ? name.slice(i + 1).toLowerCase() : ''; };
const xKind = (e) => (e.dir ? 'folder' : XEXT[xExt(e.name)] || 'file');
const XKIND = { folder: 'Folder', doc: 'Document', pdf: 'PDF', code: 'Code', image: 'Image', sheet: 'Spreadsheet', slides: 'Slides', video: 'Video', audio: 'Sound', archive: 'Archive', file: 'File' };

/* ------------------------------------------------------------ icons: monochrome, the type written in */
const xSv = (w, body, extra = '') => `<svg aria-hidden="true" width="${w}" height="${w}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" ${extra}>${body}</svg>`;
function xIcon(e, w = 16) {
  const k = xKind(e);
  if (k === 'folder') return `<span class="xic dir">${xSv(w, '<path d="M3 7.5a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" fill="currentColor" fill-opacity=".16"/>')}</span>`;
  const glyph = { image: '<circle cx="10" cy="11" r="1.6"/><path d="M7 18l4-4 2 2 2-3 3 5"/>', video: '<path d="M10.5 10.5v6l5-3z" fill="currentColor" fill-opacity=".3"/>',
    audio: '<path d="M10 17.5V11l5-1.5v6"/><circle cx="9" cy="17.5" r="1.3"/><circle cx="14" cy="15.5" r="1.3"/>', sheet: '<path d="M7.5 11h9M7.5 14.5h9M12 11v7"/>',
    slides: '<rect x="7.5" y="10.5" width="9" height="6" rx="1"/>', archive: '<path d="M12 4v2M12 8v2M12 12v2"/><rect x="10.5" y="14" width="3" height="3" rx=".6"/>' }[k];
  const tag = (xExt(e.name) || 'file').slice(0, 4).toUpperCase();
  const label = glyph ? '' : `<text class="tag" x="12" y="17.2" text-anchor="middle" fill="currentColor" stroke="none">${esc(tag)}</text>`;
  return `<span class="xic k-${k}">${xSv(w, '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>' + (glyph || '') + label)}</span>`;
}
const XUI = {
  computer: xSv(15, '<rect x="3.5" y="5" width="17" height="11" rx="2"/><path d="M2 19h20"/>'),
  server: xSv(15, '<rect x="4" y="4" width="16" height="7" rx="1.6"/><rect x="4" y="13" width="16" height="7" rx="1.6"/><path d="M8 7.5h.01M8 16.5h.01"/>'),
  search: xSv(15, '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>'),
  chev: xSv(12, '<path d="M9 6l6 6-6 6"/>'),
  down: xSv(12, '<path d="M6 9l6 6 6-6"/>'),
  back: xSv(15, '<path d="M15 6l-6 6 6 6"/>'),
  next: xSv(15, '<path d="M9 6l6 6-6 6"/>'),
  reload: xSv(14, '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 5v6h-6"/>'),
  close: xSv(15, '<path d="M6 6l12 12M18 6 6 18"/>'),
  cols: xSv(15, '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M9.2 4.5v15M14.8 4.5v15"/>'),
  grid: xSv(15, '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>'),
  plus: xSv(14, '<path d="M12 5v14M5 12h14"/>'),
  empty: xSv(40, '<path d="M3 7.5a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" stroke-dasharray="2 2.2"/>', 'stroke-width="1"'),
  nomatch: xSv(40, '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5M8.5 11h5"/>', 'stroke-width="1"'),
};
const xMarked = (text, at = []) => { const set = new Set(at); return [...text].map((c, i) => (set.has(i) ? `<mark>${esc(c)}</mark>` : esc(c))).join(''); };
const XGRID_MAX = 300;
/* The columns scrolled to the last one, never with a sliver of a cut column at the left: they start at a whole column,
   and the last one grows to fill what is left. */
function xSnap(cols) {
  const all = [...cols.children], last = all[all.length - 1];
  if (!last) return;
  last.style.minWidth = '';
  cols.scrollLeft = cols.scrollWidth;
  const first = all.find((c) => c.offsetLeft >= cols.scrollLeft - 1);
  if (!first || first === all[0]) return;
  last.style.minWidth = Math.max(last.offsetWidth, cols.clientWidth - (last.offsetLeft - first.offsetLeft)) + 'px';
  cols.scrollLeft = first.offsetLeft;
}
/* Scroll a box so `el` shows in it, without moving anything around it (the page, the dialog). */
function xReveal(el, box) {
  if (!box) return;
  const top = el.offsetTop, bottom = top + el.offsetHeight;
  if (top < box.scrollTop) box.scrollTop = top - 6;
  else if (bottom > box.scrollTop + box.clientHeight) box.scrollTop = bottom - box.clientHeight + 6;
}   /* cards drawn at most; the filter finds the rest */

/* ------------------------------------------------------------ the component */
function explorer(host, opts = {}) {
  const X = { src: opts.source || 'disk', path: '', anchor: '', home: '', sel: null, q: '', hidden: false, menu: false, box: false,
    making: false, going: false, err: '', places: [], lists: new Map(), peeks: new Map(), slow: new Set() };
  const source = () => XSOURCES[X.src];
  const viewKey = () => 'explorer:view:' + X.src;
  const view = () => localStorage.getItem(viewKey()) || opts.view || 'columns';
  const pick = opts.pick === 'folder';
  const root = document.createElement('div');
  root.className = 'xp'; root.tabIndex = 0; root.setAttribute('role', 'group'); root.setAttribute('aria-label', opts.label || 'Files');
  host.appendChild(root);

  /* A folder's listing: kept once fetched; while it comes, its column waits, with a skeleton once it is slow. */
  const keyOf = (path) => (X.hidden ? 'h:' : '') + path;
  function load(path) {
    const key = keyOf(path);
    if (X.lists.has(key)) return X.lists.get(key);
    const entry = { done: false, data: null, err: '' };
    X.lists.set(key, entry);
    const t = setTimeout(() => { if (!entry.done) { X.slow.add(key); draw(); } }, 150);
    entry.ready = source().list(path, { hidden: X.hidden }).then((d) => {
      entry.data = d;
      X.lists.set(keyOf(d.path), entry);   /* `~/code` and the path it resolves to are one folder */
      if (d.places && !X.places.length) { X.places = d.places; X.home = (d.places[0] || {}).path || ''; }
    }).catch((e) => { entry.err = e.message || 'Could not open it'; }).finally(() => { entry.done = true; clearTimeout(t); X.slow.delete(key); if (!X.going) draw(); });
    return entry;
  }
  const listed = (path) => X.lists.get(keyOf(path)) || load(path);
  const entries = (path) => { const l = listed(path); return l.done && l.data ? l.data.entries : []; };
  const entry = (path, name) => entries(path).find((e) => e.name === name);
  function peek(path) {
    if (!X.peeks.has(path)) { X.peeks.set(path, null); source().peek(path).then((p) => X.peeks.set(path, p)).catch(() => X.peeks.set(path, { err: true })).finally(draw); }
    return X.peeks.get(path);
  }
  const target = () => (X.sel ? xJoin(X.path, X.sel) : X.path);
  const chosen = () => { const e = X.sel && entry(X.path, X.sel); return e && e.dir ? xJoin(X.path, X.sel) : X.path; };
  const filtered = (path) => {
    const all = entries(path);
    if (!X.q || xIsPath(X.q)) return all.map((e) => ({ e }));
    return all.map((e) => ({ e, m: xFuzzy(X.q, e.name) })).filter((x) => x.m).sort((a, b) => b.m.score - a.m.score);
  };

  async function go(path, sel = null) {
    const l = load(path);
    X.err = '';
    if (!l.done) { X.going = true; draw(); await l.ready; X.going = false; }
    if (l.err) { X.lists.delete(keyOf(path)); X.err = l.err; draw(); return false; }
    X.path = l.data.path; X.sel = sel; X.box = false; X.making = false;
    if (!X.anchor || xChain(X.anchor, X.path)[0] !== X.anchor) X.anchor = anchorFor(X.path);
    draw(); if (opts.onMove) opts.onMove(X.path);
    return true;
  }
  /* Columns start at home when the folder is under it, else at the root. */
  const anchorFor = (path) => { const h = X.home; return h && (path === h || path.startsWith(xJoin(h, ''))) ? h : xRoot(path); };
  const label = (p) => (p === X.home ? 'Home' : xBase(p));

  /* ---------------------------------------------------- drawing */
  function rowsOf(path, depth, last) {
    const l = listed(path), key = (X.hidden ? 'h:' : '') + path;
    if (!l.done) return X.slow.has(key) ? skeleton(6) : '';
    if (l.err) return xEmpty(XUI.empty, 'Cannot open this folder', l.err);
    if (l.data.denied) return xEmpty(XUI.empty, 'Not allowed', 'Swim may not read this folder.');
    const chain = xChain(X.anchor, X.path), next = depth < chain.length - 1 ? xBase(chain[depth + 1]) : X.sel;
    const list = last ? filtered(path) : entries(path).map((e) => ({ e }));
    const making = last && X.making ? newRow() : '';
    if (!list.length) return making + (X.q && last ? xEmpty(XUI.nomatch, `No match for “${X.q}”`, 'Letters in order count: “cpt” finds CONCEPTS.md.', '<button data-x="clearq">Clear the filter</button>') : making ? '' : xEmpty(XUI.empty, 'Nothing here yet', `${label(path)} is empty.`));
    const active = last ? X.sel != null : depth === chain.length - 2 && X.sel == null;
    return making + list.map(({ e, m }) => {
      const on = e.name === next, cls = on ? (active ? 'on' : 'trail') : '';
      return `<button class="xrow ${cls} ${pick && !e.dir ? 'dim' : ''}" data-depth="${depth}" data-name="${esc(e.name)}" aria-selected="${on}">${xIcon(e)}<span class="nm">${m ? xMarked(e.name, m.at) : esc(e.name)}</span>${e.dir ? `<span class="ch">${XUI.chev}</span>` : ''}</button>`;
    }).join('') + (l.data.more ? '<div class="xmore mu">Only the first entries are listed.</div>' : '');
  }
  const newRow = () => `<div class="xrow new">${xIcon({ dir: true, name: '' })}<input class="xnew" placeholder="Folder name" aria-label="Name of the new folder"><span class="xnewerr mu"></span></div>`;
  const skeleton = (n) => `<div class="xload"></div>` + Array.from({ length: n }, (_, i) => `<div class="xrow skel" aria-hidden="true"><span class="xsk" style="width:16px;height:16px;border-radius:4px"></span><span class="xsk" style="width:${38 + (i * 37) % 45}%"></span></div>`).join('');
  const xEmpty = (art, title, text, more = '') => `<div class="xempty"><span class="art">${art}</span><b>${esc(title)}</b><span>${esc(text)}</span>${more}</div>`;

  function columns() {
    if (!X.path) return '<div class="xcols"></div>';
    const chain = xChain(X.anchor, X.path);
    return `<div class="xcols">${chain.map((p, i) => `<div class="xcol ${i === chain.length - 1 ? 'last' : ''}" data-col="${esc(p)}" role="listbox" aria-label="${esc(label(p))}">${rowsOf(p, i, i === chain.length - 1)}</div>`).join('')}</div>`;
  }
  function thumb(e, path) {
    const k = xKind(e);
    if (k === 'image' && source().image) return `<img loading="lazy" decoding="async" alt="" src="${esc(source().image(path))}" data-ic="${esc(xIcon(e, 40))}">`;
    return `<span class="big">${xIcon(e, 40)}</span>`;
  }
  function grid() {
    if (!X.path) return '<div class="xgridbox"></div>';
    const l = listed(X.path), key = (X.hidden ? 'h:' : '') + X.path;
    if (!l.done) return `<div class="xgridbox">${X.slow.has(key) ? `<div class="xload"></div><div class="xgrid">${Array.from({ length: 8 }, () => '<div class="xcard sk"><div class="xthumb"><span class="xsk"></span></div><div class="cap"><span class="xsk" style="width:70%"></span></div></div>').join('')}</div>` : ''}</div>`;
    if (l.err) return `<div class="xgridbox">${xEmpty(XUI.empty, 'Cannot open this folder', l.err)}</div>`;
    const list = filtered(X.path);
    const making = X.making ? `<div class="xfolders">${newRow()}</div>` : '';
    if (!list.length) return `<div class="xgridbox">${making}${X.q ? xEmpty(XUI.nomatch, `No match for “${X.q}”`, 'Letters in order count.', '<button data-x="clearq">Clear the filter</button>') : making ? '' : `<div class="xdrop">${xEmpty(XUI.empty, 'Nothing here yet', `${label(X.path)} is empty.`)}</div>`}</div>`;
    const dirs = list.filter((x) => x.e.dir), files = list.filter((x) => !x.e.dir);
    const name = (x) => (x.m ? xMarked(x.e.name, x.m.at) : esc(x.e.name));
    return `<div class="xgridbox">${making}${dirs.length ? `<h4>Folders</h4><div class="xfolders">${dirs.map((x) => `<button class="xfold ${X.sel === x.e.name ? 'on' : ''}" data-name="${esc(x.e.name)}">${xIcon(x.e, 20)}<span class="nm">${name(x)}</span></button>`).join('')}</div>` : ''}
      ${files.length ? `<h4>Files</h4><div class="xgrid">${files.slice(0, XGRID_MAX).map((x) => `<button class="xcard ${X.sel === x.e.name ? 'on' : ''} ${pick ? 'dim' : ''}" data-name="${esc(x.e.name)}"><div class="xthumb">${thumb(x.e, xJoin(X.path, x.e.name))}</div>
        <div class="cap">${xIcon(x.e, 16)}<div><b>${name(x)}</b><small>${xSize(x.e.size)} · ${xDate(x.e.mtime, Date.now(), true)}</small></div></div></button>`).join('')}</div>
        ${files.length > XGRID_MAX ? `<div class="xmore mu">${files.length - XGRID_MAX} more files: type to filter.</div>` : ''}` : ''}</div>`;
  }
  function preview() {
    const path = target(), e = X.sel ? entry(X.path, X.sel) : null;
    if (!X.path || (!e && !listed(X.path).done)) return '';
    const p = peek(path);
    const name = e ? e.name : label(X.path), kind = e ? xKind(e) : 'folder';
    const sub = e && !e.dir ? `${XKIND[kind]} · ${xSize(e.size)}` : p && p.count != null ? `Folder · ${p.count} item${p.count === 1 ? '' : 's'}` : 'Folder';
    let body = '';
    if (p && p.kind === 'image' && source().image) body = `<div class="xpvbody img"><img alt="" src="${esc(source().image(path))}"></div>`;
    else if (p && p.text != null) body = `<pre class="xpvbody text">${esc(p.text) || '<span class="mu">Empty file.</span>'}</pre>`;
    else if (!p && e && !e.dir) body = '<div class="xpvbody"><div class="xload"></div></div>';
    const acts = opts.actions ? opts.actions({ path, name, dir: e ? e.dir : true }) : [];
    return `<div class="xpv">
      <div class="xpvhead">${xIcon(e || { dir: true, name }, 30)}<div><b title="${esc(name)}">${esc(name)}</b><div class="mu">${esc(sub)}</div></div></div>
      ${body}
      <dl class="xmeta"><dt>Modified</dt><dd>${esc(xDate((e || p || {}).mtime) || '—')}</dd><dt>Where</dt><dd class="mono">${esc(path)}</dd></dl>
      ${acts.length ? `<div class="xacts">${acts.map((a, i) => `<button class="${i ? '' : 'main'}" data-act="${i}">${esc(a.label)}</button>`).join('')}</div>` : ''}
    </div>`;
  }
  function lightbox() {
    const imgs = entries(X.path).filter((e) => xKind(e) === 'image'), i = imgs.findIndex((e) => e.name === X.sel), e = imgs[i];
    if (!e) return '';
    return `<div class="xlb" role="dialog" aria-label="${esc(e.name)}"><div class="bar">${xIcon(e, 18)}<b>${esc(e.name)}</b><span class="mu">${i + 1} of ${imgs.length}</span><button class="xicb" data-x="unbox" aria-label="Close">${XUI.close}</button></div>
      <div class="stage"><button class="nav" data-step="-1" ${i <= 0 ? 'disabled' : ''} aria-label="Previous">${XUI.back}</button><div class="shown"><img alt="${esc(e.name)}" src="${esc(source().image(xJoin(X.path, e.name)))}"></div><button class="nav" data-step="1" ${i >= imgs.length - 1 ? 'disabled' : ''} aria-label="Next">${XUI.next}</button></div></div>`;
  }
  function crumbs() {
    const chain = X.path ? xChain(X.anchor, X.path) : [];
    const keep = 4, parts = chain.map((p) => ({ p, name: label(p) }));
    const shown = parts.length > keep ? [parts[0], { gap: true }, ...parts.slice(-(keep - 1))] : parts;
    return `<nav class="xcrumbs" aria-label="Path">${shown.map((c, i) => (i ? `<span class="sep">${XUI.chev}</span>` : '') + (c.gap ? '<span class="gap">…</span>'
      : `<button data-crumb="${esc(c.p)}" class="${c.p === X.path ? 'last' : ''}" title="${esc(c.p)}">${esc(c.name)}</button>`)).join('')}</nav>`;
  }
  function menu() {
    const sources = Object.entries(XSOURCES);
    return `<div class="xmenu" role="menu">
      ${sources.map(([id, s]) => `<button class="${id === X.src ? 'on' : ''}" data-src="${id}">${XUI[s.icon()] || XUI.computer}<span>${esc(s.name())}</span></button>`).join('')}
      ${X.places.length ? `<hr>${X.places.map((p) => `<button data-place="${esc(p.path)}"><span class="xic dir">${xIcon({ dir: true, name: '' }, 15)}</span><span>${esc(p.name)}</span></button>`).join('')}` : ''}
      <hr><label class="xcheck"><input type="checkbox" data-x="hidden" ${X.hidden ? 'checked' : ''}> Show hidden files</label></div>`;
  }

  function draw() {
    const keepQ = document.activeElement && document.activeElement.classList.contains('xq') && root.contains(document.activeElement);
    const caret = keepQ ? document.activeElement.selectionStart : 0;
    const typing = root.querySelector('.xnew'), typed = typing ? typing.value : '';
    const inside = root.contains(document.activeElement);   /* redrawn, the focused button is gone: keep the keys here */
    const scrolls = {}; root.querySelectorAll('[data-col]').forEach((c) => { scrolls[c.dataset.col] = c.scrollTop; });
    const gb = root.querySelector('.xgridbox'), gridTop = gb ? gb.scrollTop : 0;
    const s = source(), v = view(), sel = X.sel && entry(X.path, X.sel);
    const pane = preview();
    root.className = `xp x-${v}${sel && !sel.dir ? ' x-file' : ''}${pick ? ' x-pick' : ''}`;   /* prefixed: the page has a .file of its own */
    const count = listed(X.path).done && listed(X.path).data ? `${entries(X.path).length} item${entries(X.path).length === 1 ? '' : 's'}` : X.path ? 'Loading…' : '';
    root.innerHTML = `<div class="xtop">
        <button class="xsrc" data-x="menu" aria-haspopup="menu" aria-expanded="${X.menu}" title="Source and places">${XUI[s.icon()] || XUI.computer}<span class="sl">${esc(s.name())}</span>${XUI.down}</button>
        <button class="xicb xup" data-x="up" aria-label="Up a folder" title="Up a folder (⌫)">${XUI.back}</button>
        ${crumbs()}
        <label class="xsearch">${XUI.search}<input class="xq" placeholder="Filter, or type a path" value="${esc(X.q)}" autocomplete="off" spellcheck="false" aria-label="Filter this folder, or go to a path"></label>
        <div class="xview" role="radiogroup" aria-label="View"><button data-view="columns" class="${v === 'columns' ? 'on' : ''}" role="radio" aria-checked="${v === 'columns'}" title="Columns (G)">${XUI.cols}</button><button data-view="grid" class="${v === 'grid' ? 'on' : ''}" role="radio" aria-checked="${v === 'grid'}" title="Grid (G)">${XUI.grid}</button></div>
        <button class="xicb" data-x="reload" title="Read again">${XUI.reload}</button>
      </div>
      ${X.menu ? menu() : ''}
      ${X.err ? `<div class="xerr">${esc(X.err)}</div>` : ''}
      ${X.going ? '<div class="xload xgoing"></div>' : ''}
      <div class="xbody">${v === 'grid' ? grid() : columns()}${pane ? `<aside class="xpane">${pane}</aside>` : ''}</div>
      <div class="xfoot">${pick
        ? `<button class="xnewb" data-x="new">${XUI.plus} New folder</button><span class="xchosen mono" title="${esc(chosen())}">\u200e${esc(chosen())}\u200e</span><button class="outline" data-x="cancel">Cancel</button><button class="pill" data-x="choose">Choose</button>`
        : `<span>${esc(count)}</span><span class="keys"><kbd>G</kbd> view · <kbd>←</kbd><kbd>→</kbd> move · <kbd>/</kbd> filter</span>`}</div>
      ${X.box && v === 'grid' ? lightbox() : ''}`;
    root.querySelectorAll('[data-col]').forEach((c) => { if (scrolls[c.dataset.col]) c.scrollTop = scrolls[c.dataset.col]; });
    const ngb = root.querySelector('.xgridbox'); if (ngb) ngb.scrollTop = gridTop;
    const cols = root.querySelector('.xcols'); if (cols) xSnap(cols);
    root.querySelectorAll('.xrow.on, .xrow.trail, .xcard.on, .xfold.on').forEach((el) => xReveal(el, el.closest('.xcol, .xgridbox')));
    const q = root.querySelector('.xq');
    q.oninput = () => { X.q = q.value; X.err = ''; draw(); };
    if (keepQ) { q.focus(); q.setSelectionRange(caret, caret); } else if (inside && !root.contains(document.activeElement)) root.focus({ preventScroll: true });
    const n = root.querySelector('.xnew');
    if (n) { n.value = typed; n.focus(); }
  }

  /* ---------------------------------------------------- acting */
  const visible = () => filtered(X.path).map((x) => x.e);
  function openEntry(e) {
    if (!e) return;
    if (e.dir) return go(xJoin(X.path, e.name));
    if (view() === 'grid' && xKind(e) === 'image') { X.sel = e.name; X.box = true; return draw(); }
    if (opts.onOpen) opts.onOpen(xJoin(X.path, e.name));
  }
  async function makeFolder(name) {
    try { const p = await source().mkdir(X.path, name); X.lists.clear(); X.making = false; await go(p); root.focus(); }
    catch (err) { const m = root.querySelector('.xnewerr'); if (m) m.textContent = err.message || 'Could not make it'; }
  }
  function up() { if (X.sel != null && view() === 'columns') { X.sel = null; return draw(); } const was = xBase(X.path), chain = xChain(X.anchor, X.path); if (chain.length > 1) go(chain[chain.length - 2], view() === 'grid' ? was : null); else { const p = listed(X.path).data; if (p && p.parent) { X.anchor = xRoot(p.parent); go(p.parent, was); } } }
  function toggleView() { localStorage.setItem(viewKey(), view() === 'grid' ? 'columns' : 'grid'); X.box = false; draw(); }

  /* A thumbnail that cannot be read shows the file's icon. */
  root.addEventListener('error', (ev) => { const i = ev.target; if (i.tagName === 'IMG' && i.dataset.ic) { const s = document.createElement('span'); s.className = 'big'; s.innerHTML = i.dataset.ic; i.replaceWith(s); } }, true);
  root.addEventListener('click', (ev) => {
    const t = ev.target, x = t.closest('[data-x]'), what = x && x.dataset.x;
    if (X.menu && !t.closest('.xmenu') && what !== 'menu') { X.menu = false; draw(); }
    if (what === 'hidden') { X.hidden = t.checked; X.lists.clear(); return go(X.path); }
    if (what === 'menu') { X.menu = !X.menu; return draw(); }
    if (what === 'up') return up();
    if (what === 'reload') { X.lists.clear(); X.peeks.clear(); return go(X.path, X.sel); }
    if (what === 'clearq') { X.q = ''; return draw(); }
    if (what === 'unbox') { X.box = false; return draw(); }
    if (what === 'new') { X.making = true; X.q = ''; return draw(); }
    if (what === 'cancel') return opts.onCancel && opts.onCancel();
    if (what === 'choose') return opts.onPick && opts.onPick(chosen());
    const src = t.closest('[data-src]'); if (src) { X.src = src.dataset.src; X.menu = false; X.lists.clear(); X.peeks.clear(); X.anchor = ''; return go(opts.start || ''); }
    const place = t.closest('[data-place]'); if (place) { X.menu = false; X.anchor = place.dataset.place; return go(place.dataset.place); }
    const v = t.closest('[data-view]'); if (v) { localStorage.setItem(viewKey(), v.dataset.view); X.box = false; return draw(); }
    const cr = t.closest('[data-crumb]'); if (cr) return go(cr.dataset.crumb);
    const st = t.closest('[data-step]');
    if (st) { const imgs = entries(X.path).filter((e) => xKind(e) === 'image'), i = imgs.findIndex((e) => e.name === X.sel) + +st.dataset.step; if (imgs[i]) X.sel = imgs[i].name; return draw(); }
    const act = t.closest('[data-act]');
    if (act && opts.actions) { const e = X.sel ? entry(X.path, X.sel) : null; const a = opts.actions({ path: target(), name: e ? e.name : label(X.path), dir: e ? e.dir : true })[+act.dataset.act]; if (a) a.run(); return; }
    const row = t.closest('.xrow[data-name]');
    if (row) {
      const chain = xChain(X.anchor, X.path), base = chain[+row.dataset.depth], e = entry(base, row.dataset.name);
      if (!e) return;
      if (e.dir) return go(xJoin(base, e.name));
      if (base !== X.path) return go(base, e.name);
      X.sel = e.name; return draw();
    }
    const card = t.closest('.xcard[data-name], .xfold[data-name]');
    if (card) { X.sel = card.dataset.name; if (ev.detail === 2) return openEntry(entry(X.path, X.sel)); return draw(); }
  });
  root.addEventListener('keydown', (ev) => {
    const t = ev.target;
    if (t.classList.contains('xnew')) {
      ev.stopPropagation();
      if (ev.key === 'Escape') { X.making = false; draw(); root.focus(); }
      if (ev.key === 'Enter') makeFolder(t.value);
      return;
    }
    if (t.classList.contains('xq')) {
      if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); if (X.q) { X.q = ''; draw(); } root.focus(); return; }
      if (ev.key === 'Enter') {
        ev.preventDefault();
        if (xIsPath(X.q)) { const want = X.q.trim(); go(want).then((ok) => { if (ok) { X.q = ''; draw(); root.focus(); } }); return; }
        const first = visible()[0]; if (first) { X.q = ''; openEntry(first); root.focus(); }
        return;
      }
      if (ev.key === 'ArrowDown') { ev.preventDefault(); const first = visible()[0]; if (first) { X.sel = first.name; draw(); root.focus(); } }
      return;
    }
    if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
    const k = ev.key, v = view();
    const done = () => { ev.preventDefault(); ev.stopPropagation(); };
    if (k === '/') { done(); return root.querySelector('.xq').focus(); }
    if (k === 'g' || k === 'G') { done(); return toggleView(); }
    if (k === 'Escape') {
      if (X.box) { done(); X.box = false; return draw(); }
      if (X.menu) { done(); X.menu = false; return draw(); }
      if (X.q) { done(); X.q = ''; return draw(); }
      if (opts.onCancel) { done(); return opts.onCancel(); }
      return;
    }
    if (k === 'Enter') {
      done();
      const e = X.sel && entry(X.path, X.sel);
      if (pick && (!e || e.dir) && (v === 'columns' || !e)) return opts.onPick(chosen());
      return openEntry(e);
    }
    if (k === 'Backspace') { done(); return up(); }
    if (v === 'grid') {
      const list = visible(), i = list.findIndex((e) => e.name === X.sel);
      const step = (d) => { const j = Math.max(0, Math.min(list.length - 1, (i < 0 ? (d > 0 ? -1 : list.length) : i) + d)); if (list[j]) { X.sel = list[j].name; draw(); } };
      if (k === 'ArrowRight' || k === 'ArrowDown') { done(); step(1); }
      if (k === 'ArrowLeft' || k === 'ArrowUp') { done(); step(-1); }
      if (k === ' ' && X.sel) { done(); const e = entry(X.path, X.sel); if (e && xKind(e) === 'image') { X.box = !X.box; draw(); } }
      return;
    }
    const chain = xChain(X.anchor, X.path);
    if (k === 'ArrowDown' || k === 'ArrowUp') {
      done();
      const inLast = X.sel != null || chain.length === 1;
      const base = inLast ? X.path : chain[chain.length - 2];
      const list = base === X.path ? visible() : entries(base);
      if (!list.length) return;
      const cur = inLast ? X.sel : xBase(X.path);
      const i = list.findIndex((e) => e.name === cur), j = Math.max(0, Math.min(list.length - 1, (i < 0 ? -1 : i) + (k === 'ArrowDown' ? 1 : -1)));
      const e = list[j];
      if (e.dir) return go(xJoin(base, e.name));
      if (base !== X.path) return go(base, e.name);
      X.sel = e.name; return draw();
    }
    if (k === 'ArrowRight') {
      done();
      const list = visible();
      if (X.sel == null && list.length) { const e = list[0]; if (e.dir) return go(xJoin(X.path, e.name)); X.sel = e.name; return draw(); }
      return;
    }
    if (k === 'ArrowLeft') { done(); return up(); }
  });

  go(opts.start || '').then((ok) => { if (!ok) go(''); });
  return { el: root, go, get path() { return X.path; }, chosen, draw };
}

/* The folder picker: the explorer in a modal, folders to choose, files shown for context. Answers a path, or null. */
function explorerPick(start = '', { title = 'Choose a folder' } = {}) {
  return new Promise((done) => {
    const el = overlay('', { cls: 'xpick-back' });
    el.innerHTML = `<div class="xpick" role="dialog" aria-modal="true" aria-label="${esc(title)}"><div class="xpickhead"><b>${esc(title)}</b></div></div>`;
    const finish = (v) => { el.remove(); done(v); };
    el.addEventListener('click', (e) => { if (e.target === el) finish(null); });
    const x = explorer(el.querySelector('.xpick'), { pick: 'folder', start, label: title, onPick: finish, onCancel: () => finish(null) });
    x.el.focus();
  });
}
