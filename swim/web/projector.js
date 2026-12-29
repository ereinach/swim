'use strict';
/* The projector: the panel under the bar, beside the page, where a thread shows what it made, and where the browser is.

   A projection is one thing shown: a file a thread's agent projected (kept by the server, see
   swim/projector.py) or an address. The browser is the projector's own page: in the desktop window it
   is a real browser with its own logins (desktop/main.js puts it on #browserview); an address a thread
   projects opens there, or in a frame without the desktop window.

   Each kind of projection is drawn by one entry of SHOWS: the first whose `test` accepts the
   projection draws it into the box, and its pictogram in PIC marks its tab and its card. To show a new
   kind, add an entry and its pictogram; nothing else knows about kinds. */
const B = { open: false, state: {}, cur: null, drawn: '', count: null, wid: '', noBrowser: false, fresh: new Set(), tab: '', seat: null, icons: {} };   /* cur: the projection on screen, or null for the browser */
const DESK = window.swimDesktop || null;
/* The projector may live in a window of its own (desktop/windows.js, web/windows.js): this page is then that window
   (PROJ_ROLE 'projector'), where it is always open; the main window only sends it what to show (projAway). */
const PROJ_ROLE = (DESK && DESK.windows && DESK.windows.role) || 'main';
/* A place whose projector is exposed on another screen (kept in this browser, shared by the windows): { place: { wid, tid, title } }.
   The main window puts its own projector away at such a place, and the exposed window follows the main window there. */
const projExposedAll = () => { try { return JSON.parse(localStorage.getItem('projexposed')) || {}; } catch { return {}; } };
const projExposed = (place) => !!projExposedAll()[place];
function projSetExposed(place, on, info) {
  const all = projExposedAll();
  if (on) all[place] = info; else delete all[place];
  localStorage.setItem('projexposed', JSON.stringify(all));
}
const placeOfHash = (h) => {
  const p = (h || '').replace(/^#\/?/, '').split('/').map(decodeURIComponent), wid = p[0] === 'w' && p[1] ? p[1] : 'zero';
  if (wid === 'zero' && p[2] === 't' && p[4]) return p[3] + '/t/' + p[4];   /* a project's thread read from Zero (across.js): the same place as in its project */
  return wid + (p[2] === 't' && p[3] ? '/t/' + p[3] : '');
};
const hashOfPlace = (place) => { const [wid, , tid] = place.split('/'); return `#/w/${wid}` + (tid ? `/t/${tid}` : ''); };
/* The projector window is open and this place is exposed in it. Without a second screen the window is closed, so it is false. */
const projAway = () => PROJ_ROLE === 'main' && !!(DESK && DESK.windows && DESK.windows.has('projector')) && projExposed(projPlace());
const projSend = (msg) => DESK.windows.send('projector', { ...msg, hash: location.hash });
if (DESK && DESK.mac) document.documentElement.classList.add('desk');

/* How many screens there are (the Expose button shows from two). A window started before Expose was built has no
   `windows.expose` (its own code loads only when it is quit and opened again): with two screens the button then shows
   greyed and says so (EXPOSE_OLD), rather than being missing with no word. */
const EXPOSE_OLD = "This window's own code is too old to show the projector on another screen, even if you just opened it: it runs the Swim checkout on this Mac, which has not got that change yet. Update that checkout (git pull), then quit Swim (menu bar icon, Quit Swim) and open it again.";
/* The same for the browser's tabs: a window from before them has no `browser.close` (Cmd+T, newTab). */
const TABS_OLD = "This window's own code is from before the browser had tabs: a new tab would take the place of the one on screen. Quit Swim (menu bar icon, Quit Swim) and open it again to load it (if Swim runs on another machine, update this Mac's checkout first: git pull).";
let screenCount = 1;
function screensWatch() {
  if (!DESK || !DESK.windows || !DESK.screens || PROJ_ROLE !== 'main') return;
  const ask = () => DESK.screens.list().then((l) => { const n = l && l.screens ? l.screens.length : 1; if (n !== screenCount) { screenCount = n; if (B.open) { $('#projbar').dataset.html = ''; projector(); } } }).catch(() => {});
  ask(); DESK.screens.onChange(ask);
}
const projExt = (p) => ((p.name || '').match(/\.([^.]+)$/)?.[1] || '').toLowerCase();
const projView = async (src) => {
  const r = await fetch(src + (src.includes('?') ? '&' : '?') + 'view=1'), d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail ? `This file could not be shown: ${String(d.detail).replace(/\.$/, '')}.` : 'This file could not be read.');
  return d;
};
const projText = async (src) => { const r = await fetch(src); if (!r.ok) throw new Error('This projection could not be read.'); return r.text(); };
/* Rows of a CSV or TSV file: quoted cells, doubled quotes and line breaks inside quotes. */
function cells(text, sep) {
  const rows = [[]];
  let cell = '', quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) { if (c === '"' && text[i + 1] === '"') { cell += '"'; i++; } else if (c === '"') quoted = false; else cell += c; }
    else if (c === '"' && !cell) quoted = true;
    else if (c === sep) { rows[rows.length - 1].push(cell); cell = ''; }
    else if (c === '\n') { rows[rows.length - 1].push(cell); cell = ''; rows.push([]); }
    else if (c !== '\r') cell += c;
  }
  rows[rows.length - 1].push(cell);
  return rows.filter((r) => r.length > 1 || r[0] !== '');
}
const TABLE_MAX = 2000;
function tableOf(rows) {
  const [head, ...body] = rows, num = (v) => v !== '' && !isNaN(Number(String(v).replace(/[,%$€£\s]/g, '')));
  const right = (head || []).map((_, i) => body.length > 0 && body.every((r) => r[i] == null || r[i] === '' || num(r[i])));
  const row = (r, tag) => '<tr>' + (head || []).map((_, i) => `<${tag}${right[i] ? ' class="n"' : ''}>${esc(r[i] ?? '')}</${tag}>`).join('') + '</tr>';
  return `<div class="ptable"><table><thead>${row(head || [], 'th')}</thead><tbody>${body.slice(0, TABLE_MAX).map((r) => row(r, 'td')).join('')}</tbody></table></div>
    <div class="pfoot mu">${body.length} row${body.length === 1 ? '' : 's'}${body.length > TABLE_MAX ? `, the first ${TABLE_MAX} shown` : ''}</div>`;
}
/* The same for the browser pane, which wants a whole address: only when this page is not on the server's own screen. */
const devFar = (url) => { const u = devUrl(String(url || '').trim().replace(/^(?=(localhost|127\.0\.0\.1|0\.0\.0\.0)(:\d+)?(\/|$))/i, 'http://')); return S.host && !S.host.local && u.startsWith('/dev/') ? location.origin + u : url; };
/* A project's dev server runs where Swim does: its page is framed through Swim's dev proxy (swim/devproxy.py). */
const devUrl = (url) => { try { const u = new URL(url); return /^(localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])$/.test(u.hostname) && +u.port >= 1024 && u.port !== location.port ? `/dev/${u.port}${u.pathname}${u.search}${u.hash}` : url; } catch { return url; } };
const pframe = (src, sandbox, find) => `<iframe class="pframe" src="${esc(src)}" ${sandbox ? `sandbox="${sandbox}"` : ''} ${find ? 'data-find-frame' : ''} referrerpolicy="no-referrer"></iframe>`;   /* find: it holds framefind.js, find.js searches in it */
/* The pictogram of each kind, on its tab and its card: 14px, drawn with the same line as Swim's own icons. */
const pic = (d) => `<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const PIC = {
  browser: pic('<rect x="3" y="4.5" width="18" height="15" rx="2.5"/><path d="M3 9h18M6.5 6.8h.01M9 6.8h.01"/>'),
  address: pic('<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.4 2.5 3.5 5.3 3.5 8.5s-1.1 6-3.5 8.5c-2.4-2.5-3.5-5.3-3.5-8.5s1.1-6 3.5-8.5z"/>'),
  figure: pic('<rect x="3" y="9" width="6" height="6" rx="1.5"/><rect x="15" y="3.5" width="6" height="5" rx="1.5"/><rect x="15" y="15.5" width="6" height="5" rx="1.5"/><path d="M9 12h3M12 6v12M12 6h3M12 18h3"/>'),
  sheet: pic('<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M3.5 9.5h17M3.5 14.5h17M10 9.5v10"/>'),
  word: pic('<path d="M6 2.5h8l4.5 4.5v14.5H6z"/><path d="M14 2.5V7h4.5M9 12h6M9 15h6M9 18h4"/>'),
  image: pic('<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><circle cx="9" cy="10" r="1.6"/><path d="m4 18 5-5 3.5 3.5L15 14l5 4.5"/>'),
  audio: pic('<path d="M9 18V5.5l11-2V16"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/>'),
  video: pic('<rect x="3" y="5.5" width="13" height="13" rx="2.5"/><path d="m16 10.5 5-3v9l-5-3"/>'),
  page: pic('<path d="m8.5 8-4 4 4 4M15.5 8l4 4-4 4M13.5 5.5l-3 13"/>'),
  pdf: pic('<path d="M6 2.5h8l4.5 4.5v14.5H6z"/><path d="M14 2.5V7h4.5M9 12.5h6M9 16h4"/>'),
  table: pic('<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M3.5 9.5h17M3.5 14.5h17M10 9.5v10"/>'),
  data: pic('<path d="M9 4.5c-2 0-2.5 1-2.5 2.5v2.5c0 1.2-.8 2.5-2.5 2.5 1.7 0 2.5 1.3 2.5 2.5V17c0 1.5.5 2.5 2.5 2.5M15 4.5c2 0 2.5 1 2.5 2.5v2.5c0 1.2.8 2.5 2.5 2.5-1.7 0-2.5 1.3-2.5 2.5V17c0 1.5-.5 2.5-2.5 2.5"/>'),
  markdown: pic('<path d="M5 6h14M5 10h14M5 14h14M5 18h9"/>'),
  document: pic('<path d="M5 6h14M5 10h14M5 14h14M5 18h9"/>'),
  text: pic('<path d="M5 6h14M5 10h10M5 14h14M5 18h7"/>'),
  file: pic('<path d="M6 2.5h8l4.5 4.5v14.5H6z"/><path d="M14 2.5V7h4.5"/>'),
  code: pic('<path d="M6 2.5h8l4.5 4.5v14.5H6z"/><path d="M14 2.5V7h4.5M10 12l-2 2 2 2M14 12l2 2-2 2"/>'),
  bookmark: pic('<path d="M6.5 3.5h11v17l-5.5-4-5.5 4z"/>'),
  refresh: pic('<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4v4.5H15"/>'),
  pin: pic('<path d="M9 3.5h6l-1 6 3.5 3.5h-11L10 9.5zM12 13v7.5"/>'),
  folder: pic('<path d="M3.5 6.5a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2v8.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>'),
};
const SHOWS = [
  /* the exposed projector with every tab closed (NONE): nothing, and a way back to the browser */
  { name: 'none', test: (p) => !!p.none, draw: (box) => {
    box.innerHTML = `<div class="pscroll pnone mu"><div>Nothing is open here.</div>${DESK ? '<button type="button" class="btn">Open the browser</button>' : ''}</div>`;
    const b = box.querySelector('button'); if (b) b.onclick = () => openBrowser();
  } },
  /* a file or a folder a conversation names, opened from its link (files.js): the owner reads and edits it */
  /* Markdown, a file or a projection: the viewer and editor (mdview.js) */
  { name: 'markdown', test: (p) => (!!p.file && !p.dir && /\.(md|markdown)$/i.test(p.file)) || (!p.file && !p.url && !p.figure && /^(md|markdown)$/.test(projExt(p))), draw: async (box, p, src) => { if (typeof mdView === 'function') return mdView(box, p, src); box.innerHTML = `<div class="pscroll"><div class="msg"><div class="body doc">${md(await projText(src))}</div></div></div>`; } },   /* the phone's page has no editor */
  { name: 'folder', test: (p) => !!p.file && !!p.dir, draw: (box, p) => fileView(box, p) },
  { name: 'code', test: (p) => !!p.file && !p.dir, draw: (box, p) => fileView(box, p) },
  /* an agent's drawing, enlarged from its reply (figures.js): drawn in the page, so it keeps the page's colours */
  { name: 'figure', test: (p) => !!p.figure, draw: async (box, p, src) => { box.innerHTML = `<div class="pscroll pfig">${cleanSvg(await projText(src), 'pf-') || ''}</div>`; } },
  { name: 'address', test: (p) => !!p.url, draw: (box, p) => { box.innerHTML = pframe(devUrl(p.url)); } },
  { name: 'image', test: (p) => /^(png|jpe?g|gif|webp|avif|svg)$/.test(projExt(p)), draw: (box, p, src) => { box.innerHTML = `<div class="pscroll"><img class="pimg" src="${src}" alt="${esc(p.title)}"></div>`; } },
  /* sound and film, played by the browser's own player, which asks the server for the part it needs (Range) */
  { name: 'audio', test: (p) => /^(mp3|wav|m4a|aac|ogg|oga|opus|flac)$/.test(projExt(p)), draw: (box, p, src) => { box.innerHTML = `<div class="pscroll pmedia"><div class="paudio"><div class="nm">${esc(p.title)}</div><audio controls preload="metadata" src="${src}"></audio></div></div>`; } },
  { name: 'video', test: (p) => /^(mp4|m4v|mov|webm|ogv)$/.test(projExt(p)), draw: (box, p, src) => { box.innerHTML = `<div class="pscroll pmedia"><video class="pvideo" controls preload="metadata" playsinline src="${src}"></video></div>`; } },
  /* a page runs its own scripts, in a sandbox: it gets nothing of Swim's (the server says so too) */
  { name: 'page', test: (p) => /^html?$/.test(projExt(p)), draw: (box, p, src) => { box.innerHTML = pframe(src, 'allow-scripts allow-forms allow-modals allow-popups', true); } },
  { name: 'pdf', test: (p) => projExt(p) === 'pdf', draw: (box, p, src) => { box.innerHTML = pframe(src); } },
  { name: 'table', test: (p) => /^(csv|tsv)$/.test(projExt(p)), draw: async (box, p, src) => { box.innerHTML = `<div class="pscroll">${tableOf(cells(await projText(src), projExt(p) === 'tsv' ? '\t' : ','))}</div>`; } },
  { name: 'data', test: (p) => projExt(p) === 'json', draw: async (box, p, src) => {
    const text = await projText(src);
    let data = null;
    try { data = JSON.parse(text); } catch (err) { /* shown as written */ }
    const flat = (v) => v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v);
    const list = Array.isArray(data) && data.length && data.every((x) => x && typeof x === 'object' && !Array.isArray(x)) ? data : null;
    const keys = list ? [...new Set(list.flatMap((x) => Object.keys(x)))] : [];
    box.innerHTML = `<div class="pscroll">${list ? tableOf([keys, ...list.map((x) => keys.map((k) => flat(x[k])))]) : `<pre class="kpre">${esc(data == null ? text : JSON.stringify(data, null, 2))}</pre>`}</div>`;
  } },
  /* a spreadsheet or a Word document: read into data by the server (swim/office.py, `view=1` on the file's address) */
  { name: 'sheet', test: (p) => /^(xlsx|xlsm|xls|ods)$/.test(projExt(p)), draw: async (box, p, src) => {
    const { sheets } = await projView(src);
    if (!sheets.length) { box.innerHTML = '<div class="pscroll mu">This spreadsheet has no sheet.</div>'; return; }
    const one = (i) => {
      const s = sheets[i];
      box.innerHTML = `<div class="pscroll">${sheets.length > 1 ? `<div class="psheets" role="tablist">${sheets.map((x, j) => `<button type="button" role="tab" data-sheet="${j}" aria-selected="${i === j}">${esc(x.name)}</button>`).join('')}</div>` : ''}
        ${s.rows.length ? tableOf(s.rows) : '<div class="mu">This sheet is empty.</div>'}${s.more ? '<div class="pfoot mu">The sheet goes on: open the file to see it all.</div>' : ''}</div>`;
      box.querySelectorAll('[data-sheet]').forEach((b) => { b.onclick = () => one(+b.dataset.sheet); });
    };
    one(0);
  } },
  { name: 'word', test: (p) => /^(docx?|odt)$/.test(projExt(p)), draw: async (box, p, src) => {
    const { paragraphs } = await projView(src);
    box.innerHTML = `<div class="pscroll"><div class="msg"><div class="body doc pword">${paragraphs.map((t) => t.trim() ? `<p>${esc(t)}</p>` : '').join('') || '<span class="mu">Empty.</span>'}</div></div></div>`;
  } },
  { name: 'text', test: (p) => (p.size || 0) < 2 * 1048576 && !/^(zip|gz|tar|tgz|7z|dmg|exe|bin|docx?|xlsx?|xlsm|ods|odt|odp|pptx?|mp[34]|mov|wav|webm|ttf|otf|woff2?)$/.test(projExt(p)), draw: async (box, p, src) => { box.innerHTML = `<div class="pscroll"><pre class="kpre">${esc(await projText(src))}</pre></div>`; } },
  { name: 'file', test: () => true, draw: (box, p, src) => { box.innerHTML = `<div class="pscroll mu">This kind of file cannot be shown here. <a href="${src}" target="_blank" rel="noopener">Open ${esc(p.name)}</a></div>`; } },
];

const kindOf = (p) => SHOWS.find((k) => k.test(p)).name;
const projSrc = (c) => c.p.url || c.p.src || `/api/ws/${c.wid}/threads/${c.tid}/projections/${encodeURIComponent(c.p.id)}`;
/* The tabs the owner closed, per thread (kept in this browser). A click on its card, or a new projection, opens one again. */
const closedTabs = () => { try { return JSON.parse(localStorage.getItem('projclosed')) || {}; } catch { return {}; } };
function setClosed(tid, id, on) {
  const all = closedTabs(), ids = new Set(all[tid] || []);
  if (on) ids.add(id); else if (!ids.delete(id)) return;
  if (ids.size) all[tid] = [...ids]; else delete all[tid];
  localStorage.setItem('projclosed', JSON.stringify(all));
}
/* An artefact: a projection the owner pinned (the pin button of its tab's bar), a central piece of its thread. Kept on the
   thread by title (`artefacts`, swim/projector.py), so projected again it is the newest one. Its tab comes first, has a
   pin where the others have their close, and the thread's projector stays open (projHeld). */
const projLocal = (p) => String(p.id).startsWith('f:');   /* a file tab kept in this browser (files.js), not a projection of the thread */
const isArtefact = (p, t = shownThread()) => !!p && !!t && !projLocal(p) && !p.none && (t.artefacts || []).includes(p.title);
/* The site on screen in the browser, and a file opened from a link, are pinned too (swim/projector.py, `keep`): each
   becomes a projection of the thread, an address or a file's path. */
const browserAt = () => { const u = B.state && B.state.url; return u && u !== 'about:blank' ? u : ''; };
const artWith = (t, key, v) => (v && t && projections().find((p) => isArtefact(p, t) && p[key] === v)) || null;
/* The pin mark of a thread in the lists: it has artefacts. */
const artBadge = (n) => (n ? `<span class="artb" title="${n} artefact${n === 1 ? '' : 's'}" aria-label="${n} artefact${n === 1 ? '' : 's'}">${PIC.pin}</span>` : '');
/* What the thread on screen has projected, in order, and only the last one under each title, but for the tabs closed.
   Its artefacts come first, in the order they were pinned, and are never closed. */
function projections() {
  const t = shownThread(), seen = new Set(), opened = openedFiles(t);
  if (!t) return opened;
  const closed = new Set(closedTabs()[t.id] || []), pins = t.artefacts || [];
  const last = [...(t.projections || [])].reverse().filter((p) => !seen.has(p.title) && seen.add(p.title)).reverse();
  const arts = pins.map((title) => last.find((p) => p.title === title)).filter(Boolean);
  return [...arts, ...last.filter((p) => !arts.includes(p) && !closed.has(p.id)), ...opened.filter((o) => !o.file || !arts.some((a) => a.file === o.file))];
}
/* A thread with an artefact keeps its projector open: the artefact to show there, or null. Not where the projector
   covers the page (a narrow window). */
function projHeld() {
  if (PROJ_ROLE !== 'main' || !$('#projector') || (typeof matchMedia === 'function' && matchMedia('(max-width: 640px)').matches)) return null;
  const t = shownThread();
  return (t && (t.artefacts || []).length && projections().find((p) => isArtefact(p, t))) || null;
}
/* A projection of the place on screen by its id: the thread's own, or a file opened from a link (files.js). */
const openedFiles = (t) => typeof fileTabs === 'function' ? fileTabs(S.route.wid, t ? t.id : '') : [];   /* files.js, where it is loaded */
/* A Markdown text projected again under the same title is the same document: shown live from its file (mdview.js), so
   the tab on screen stays as it is and only takes the newest projection's name. `projLive`: that newest one, when there is. */
const projIsMd = (p) => !!p && !p.file && !p.url && !p.figure && /^(md|markdown)$/.test(projExt(p));
function projLive(t, p) {
  if (!t || !projIsMd(p)) return null;
  const last = [...(t.projections || [])].reverse().find((q) => q.title === p.title);
  return last && last !== p && projIsMd(last) && !!last.source && (!p.source || p.source === last.source) ? last : null;
}
/* The exposed projector with every tab closed: its window stays, with nothing in it. Held as a projection that has no
   tab (`none`), so that all that asks "is the browser on screen?" (`!B.cur`) hears no. */
const NONE = { id: 'none:', title: '', none: true };
const projFind = (t, id) => (id === NONE.id ? NONE : (id.startsWith('f:') ? openedFiles(t) : (t && t.projections) || []).find((p) => p.id === id) || null);
function projEmpty() {
  const t = shownThread();
  B.cur = { wid: S.route.wid, tid: t ? t.id : '', p: NONE }; B.noBrowser = true;
  showProjector();
}
/* A tab's close button: closing the one on screen shows its neighbour, and the last one closes the projector (in its
   own window, where there is nothing to close it into, it is left empty). */
function closeTab(id) {
  if (isArtefact(projFind(shownThread(), id))) return;   /* an artefact stays: unpinned first */
  const tabs = [...$('#projtabs').querySelectorAll('[data-proj]')].map((b) => b.dataset.proj), i = tabs.indexOf(id);
  const site = !isBTab(id) && DESK ? projFind(shownThread(), id) : null, btab = isBTab(id) ? id : site && site.url ? 'p:' + id : null;   /* a tab of the browser: its page closes with it */
  const on = btab !== null ? !B.cur && B.tab === btab : !!B.cur && B.cur.p.id === id;
  if (btab !== null) browserTabClose(btab);
  if (isBTab(id)) { /* out of the browser's own list (browserTabClose) */ } else if (id.startsWith('f:')) fileTabClose(S.route.wid, shownThread() ? shownThread().id : '', id); else setClosed(shownThread().id, id, true);
  const rest = tabs.filter((x) => x !== id);
  if (!on) return projector();
  if (!rest.length) { B.noBrowser = true; return PROJ_ROLE === 'projector' ? projEmpty() : closeProjector(); }
  const next = rest[Math.min(i, rest.length - 1)];
  if (isBTab(next)) return openBrowser(undefined, false, next);
  const t = shownThread(), p = projFind(t, next);
  if (p && p.url && DESK) return openProjection(p);
  B.cur = { wid: S.route.wid, tid: t ? t.id : '', p };
  projector();
}
/* A tab of the browser closed: out of this place's list, its page closed (desktop/main.js) and where it was forgotten.
   The first tab while its thread's agent is at work in it only leaves the bar: its page stays the agent's. */
function browserTabClose(tab) {
  const held = tab === '' && (() => { const was = B.tab; B.tab = ''; const h = browserHeld(); B.tab = was; return !!h; })();
  const tabs = browserTabs().filter((b) => b.id !== tab);
  btabsKeep(tabs.length ? tabs : [{ id: '' }], B.tab === tab ? (tabs[0] ? tabs[0].id : '') : B.tab || '');
  if (held) return;
  const key = projPlace() + (tab ? '#' + tab : '');
  localStorage.removeItem('browser:' + key);
  delete B.icons[key];
  if (B.at === key) { B.at = ''; B.state = {}; }
  if (DESK && DESK.browser.close) DESK.browser.close(S.route.wid || 'zero', browserTid(), tab);
}
const browserRect = () => { const r = $('#browserview').getBoundingClientRect(); return { x: r.left, y: r.top, width: r.width, height: r.height }; };
/* Each place has its own projector: a thread its own (open or closed, on which tab), a workspace's other pages theirs,
   and each workspace its own width. Kept in this browser. Arriving somewhere puts the projector as it was left there;
   a place never seen has it closed. */
const PS = { place: null };
const projPlace = () => (S.route.wid || 'zero') + (S.route.page === 'thread' ? '/t/' + S.route.arg : '');
const projPlaces = () => { try { return JSON.parse(localStorage.getItem('projplaces')) || {}; } catch { return {}; } };
function projRemember() {
  if (!PS.place || projPlace() !== PS.place) return;   /* on the way to another place: not yet its state */
  const all = projPlaces(), now = B.open ? { open: true, tab: B.cur ? B.cur.p.id : '' } : { open: false };
  if (JSON.stringify(all[PS.place] || { open: false }) === JSON.stringify(now)) return;
  if (now.open) all[PS.place] = now; else delete all[PS.place];
  const keys = Object.keys(all);
  for (const k of keys.slice(0, Math.max(0, keys.length - 500))) delete all[k];   /* the oldest go */
  localStorage.setItem('projplaces', JSON.stringify(all));
}
const projWidthKey = (wid) => 'projw:' + (wid || 'zero');
function projWidth() {
  const own = localStorage.getItem(projWidthKey(S.route.wid)), w = own !== null ? +own : +localStorage.getItem('projw');   /* projw: the one width kept before */
  if (w) document.documentElement.style.setProperty('--pw', w + 'px'); else document.documentElement.style.removeProperty('--pw');
}
/* Called by the router once the page is drawn: the projector as this place left it. */
function projArrive() {
  if (PROJ_ROLE === 'main' && projExposed(projPlace()) && DESK && DESK.windows && DESK.windows.expose && !DESK.windows.has('projector')) {
    DESK.windows.expose();   /* exposed, and its screen is there again: the window opens (the roles' news puts the projector away here) */
  }
  if (projAway()) { PS.place = projPlace(); if (B.open) projAside(); return; }
  projLand();
  if (PROJ_ROLE === 'projector' && !B.open) openBrowser();   /* its own window is never empty: the browser at least */
}
function projLand() {
  const here = projPlace();
  if (here === PS.place) return;
  const was = PS.place;
  PS.place = here;
  if (!was || was.split('/')[0] !== here.split('/')[0]) projWidth();
  const s = projPlaces()[here], art = projHeld();   /* a thread with an artefact: never closed */
  if (!s || !s.open) { if (art) return openProjection(art, true); if (B.open) closeProjector(); return; }
  if (s.tab === NONE.id) { if (PROJ_ROLE === 'projector') return projEmpty(); if (B.open) closeProjector(); return; }   /* left empty in its own window */
  const t = shownThread(), p = s.tab ? projFind(t, s.tab) : null;
  if (p) return openProjection(p, true);   /* restored, not asked: an agent driving the browser keeps its page */
  if (DESK) return openBrowser(undefined, true);
  if (art) return openProjection(art, true);
  if (B.open) closeProjector();
}
function showProjector() {
  B.open = true;
  document.body.classList.add('projecting');
  $('#projector').hidden = false;
  projector();
  place(); D.bar = ''; dock();
}
function closeProjector() {
  if (PROJ_ROLE === 'projector') return openBrowser();   /* its own window has nothing to close into: the browser (a tab's own close leaves it empty, closeTab) */
  const art = B.open && projHeld();   /* a thread with an artefact keeps its projector open */
  if (art) { if (!B.cur && !DESK) openProjection(art); return; }
  if (typeof annotateOff === 'function') annotateOff();   /* annotate.js */
  B.open = false; B.cur = null; B.drawn = '';
  projRemember();
  document.body.classList.remove('projecting');
  $('#projector').hidden = true;
  $('#projview').innerHTML = '';
  if (DESK) DESK.browser.hide();
  if (typeof homeSync === 'function') homeSync();
  place(); D.bar = ''; dock();
}
/* The projector went to its own window: put away here, without remembering it closed (that window remembers). */
function projAside() {
  B.open = false; B.cur = null; B.drawn = '';
  document.body.classList.remove('projecting');
  $('#projector').hidden = true;
  $('#projview').innerHTML = '';
  place(); D.bar = ''; dock();
}
/* The browser, on an address or where it was. Without the desktop window there is none: a link opens in a new tab. */
/* Each thread has its own page in the browser (a pane, desktop/panes.js), and a workspace one more for its pages outside
   a thread; all of a workspace's share its sign-ins (desktop/main.js). The one shown is the place's on screen (projPlace),
   and where each was is kept under its place. */
const browserKey = () => 'browser:' + paneKey();
const browserTid = () => (S.route.page === 'thread' && S.route.arg) || '';
/* The browser's tabs. A place has one to start with (its id ''), the one its thread's agent acts in; the + button (Cmd+T)
   opens more (`b:<random>`), each a pane of its own, live until closed. Kept per place in this browser (`btabs:<place>`:
   their ids and titles, and which one shows, `on`). A site a reply projected is a tab too, its projection's (`p:<its id>`),
   listed with the thread's projections. B.tab: the one this place shows; paneKey: its pane's name (desktop/panes.js). */
const isBTab = (id) => id === '' || String(id).startsWith('b:');
const paneKey = () => projPlace() + (B.tab ? '#' + B.tab : '');
const btabsRead = (place = projPlace()) => { try { const s = JSON.parse(localStorage.getItem('btabs:' + place)); return s && Array.isArray(s.tabs) ? s : { tabs: [{ id: '' }], on: '' }; } catch { return { tabs: [{ id: '' }], on: '' }; } };
function btabsKeep(tabs, on, place = projPlace()) {
  if (tabs.length === 1 && tabs[0].id === '' && !tabs[0].title && !on) localStorage.removeItem('btabs:' + place);   /* as every place starts */
  else localStorage.setItem('btabs:' + place, JSON.stringify({ tabs, on }));
}
const browserTabs = () => { const l = btabsRead().tabs.filter((b) => b && isBTab(b.id)); return l.length ? l : [{ id: '' }]; };
/* Arriving at a place: the tab it showed last, when it is still there. */
function browserSeat() {
  const here = projPlace();
  if (B.seat === here) return;
  B.seat = here;
  const s = btabsRead(), on = typeof s.on === 'string' ? s.on : '';
  const there = isBTab(on) ? browserTabs().some((b) => b.id === on) : on.startsWith('p:') && projections().some((p) => p.url && 'p:' + p.id === on);
  B.tab = there ? on : browserTabs()[0].id;
}
/* Show another tab of the browser (the owner's click, a tab just made, the pilot's own page). */
function browserTab(id) {
  browserSeat();
  const s = btabsRead(), tabs = s.tabs.filter((b) => b && isBTab(b.id));
  if (isBTab(id) && !tabs.some((b) => b.id === id)) { if (id === '') tabs.unshift({ id }); else tabs.push({ id }); }
  B.tab = id;
  btabsKeep(tabs.length ? tabs : [{ id: '' }], id);
}
/* The browser is a view of the desktop window, drawn above the whole page: no z-index puts a modal over it.
   So while anything is in the top layer (every overlay is: a modal, a take-over, the screensaver; core.js) it is put
   away, and comes back after. By rule, not by list: a new overlay is covered with nothing to add here. */
const COVERS = 'dialog.overlay[open], dialog.overlay:popover-open, #projector.home';   /* .home: the browser's home shows (browserhome.js) */
const covered = () => !!document.querySelector(COVERS);
/* The thread whose agent drives the pane on screen now ({tid, title}), or null: this thread's own agent, at work in its
   pane (swim/pilot.py `browsing`), or the one holding a browser that is one for the workspace (`held`: a window from
   before the panes). While there is one, the projector never navigates the pane by itself: a multi-page form an agent
   fills must not change under it. */
const browserHeld = () => {
  const w = typeof ws === 'function' ? ws() : null, tid = browserTid();
  /* an agent acts in its thread's first tab: the others are the owner's alone */
  if (!B.tab && w && tid && (w.browsing || []).includes(tid)) { const t = typeof shownThread === 'function' ? shownThread() : null; return { tid, title: (t && t.title) || '', own: true }; }
  return (w && w.browser) || null;
};
/* `auto`: the projector asks by itself (a place's tab restored, a site a reply projected, the pilot's own page shown),
   not the owner's hands. Held by an agent, it shows the pane as it stands. */
function browserShow(url, auto) {
  browserSeat();
  B.wid = S.route.wid || 'zero'; B.at = paneKey();
  const held = browserHeld();
  if (held && auto) url = '';
  /* asked for a page while the browser's home shows (an empty tab): the home gives way to it */
  if (url && $('#projector').classList.contains('home')) { B.state = { ...B.state, url }; if (typeof homeSync === 'function') homeSync(); }
  /* where it was, unless an agent has it; a projected site's tab never opened here before: its address */
  const site = B.tab.startsWith('p:') ? projections().find((p) => p.url && 'p:' + p.id === B.tab) : null;
  const go = url || (B.state.url || held ? '' : localStorage.getItem(browserKey()) || (site ? devFar(site.url) : ''));
  if (covered()) {
    /* The pane loads in the workspace it was last shown for (desktop/main.js): shown first, so the page loads in this
       one's, then put away under what covers it. */
    if (go) DESK.browser.show(browserRect(), go, B.wid, browserTid(), B.tab || '');
    DESK.browser.hide();
    return;
  }
  DESK.browser.show(browserRect(), go, B.wid, browserTid(), B.tab || '');
}
/* An address typed or picked: opened in this workspace's pane, a local one through the dev proxy. */
function browserGo(text) {
  const url = devFar(String(text || '').trim());
  if (!url) return;
  $('#browserurl').blur();
  B.state = { ...B.state, url };   /* not empty any more: the home gives way to the page */
  if (typeof homeSync === 'function') homeSync();
  browserShow('');   /* this workspace's pane first: `go` loads in the one shown last */
  DESK.browser.go(url);
}
/* `tab`: in that tab of the browser (browserTab); else the one this place shows. */
function openBrowser(url, auto, tab) {
  url = url && devFar(url);
  if (!DESK) { if (url && !auto) window.open(url, '_blank', 'noopener'); return; }
  if (projAway()) return projSend({ browse: url || '', auto: !!auto, ...(typeof tab === 'string' ? { btab: tab } : {}) });
  B.cur = null; B.noBrowser = false;
  browserSeat();
  if (typeof tab === 'string' && tab !== B.tab) browserTab(tab);
  if (B.at !== paneKey()) B.state = {};   /* another pane: its page is told when it shows */
  showProjector();
  browserShow(url, auto);
  if (!url && !B.state.url && !localStorage.getItem(browserKey())) $('#browserurl').focus();
}
/* A workspace's browser, opened from elsewhere (a ring's Join, the floating meeting closed: desktop/mini.js): the page
   moves to the workspace first (where the owner last was in it), then its browser shows, on url when given. With `tid`,
   to that thread: the meeting floated out of its pane. */
function browserIn(wid, url, tid, tab) {
  const want = wid + (tid ? '/t/' + tid : '');
  if (tid ? projPlace() !== want : (S.route.wid || 'zero') !== wid) go(`#/w/${encodeURIComponent(wid)}` + (tid ? `/t/${encodeURIComponent(tid)}` : ''));
  const since = Date.now();
  const open = () => {
    if ((tid ? projPlace() === want : (S.route.wid || 'zero') === wid) && PS.place === projPlace()) return openBrowser(url, false, typeof tab === 'string' && tab ? tab : undefined);   /* arrived: its projector restored */
    if (Date.now() - since < 3000) setTimeout(open, 50);   /* the route follows the address on its next render */
  };
  open();
}
/* Cmd+T, as in a browser: the projector opens on the browser, from any page, its address ready to type in. */
function newTab() {
  if (!DESK) return toggleProjector();
  if (projAway()) return projSend({ browse: '', tab: true, focus: true });
  browserSeat();
  /* a tab of its own, as in a browser; but the one on screen when it is still empty, or when no tab shows at all */
  const empty = B.open && !B.cur && isBTab(B.tab) && !browserAt() && !B.state.loading;
  if (!B.open || B.noBrowser || empty) openBrowser();
  else if (!DESK.browser.close) return alert(TABS_OLD);   /* a window from before the tabs (desktop/preload.js): one pane per place, which the new tab's page would replace */
  else openBrowser(undefined, false, 'b:' + Math.random().toString(36).slice(2, 8));
  $('#browserurl').value = '';
  $('#browserurl').focus();
  $('#browserurl').select();
}
function openProjection(p, auto) {
  const t = shownThread();
  if (!p || (!t && !p.file && !p.src)) return;
  if (p.url && DESK) {   /* a real browser shows any site; a frame shows only those that allow it. In a tab of its own, as it was left there */
    setClosed(t.id, p.id, false);
    B.fresh.delete(p.id);
    const tab = 'p:' + p.id, left = localStorage.getItem('browser:' + projPlace() + '#' + tab);
    return openBrowser(left ? undefined : p.url, auto, tab);
  }
  const art = p.file && projLocal(p) ? artWith(t, 'file', p.file) : null;   /* opened from a link again, and pinned: its artefact */
  if (art) { art.line = p.line; p = art; }
  if (!projLocal(p)) setClosed(t.id, p.id, false);
  B.fresh.delete(p.id);
  if (projAway()) return projSend({ project: p.id, auto: !!auto });
  B.cur = { wid: S.route.wid, tid: t ? t.id : '', p };
  showProjector();
}
/* A tab's refresh button: the browser's page loads again; a projection is drawn again from its file. A tab not on
   screen is opened first, which draws it afresh. */
function projRefresh(id) {
  const site = !isBTab(id) && DESK ? projFind(shownThread(), id) : null, btab = isBTab(id) ? id : site && site.url ? 'p:' + id : null;
  if (btab !== null) {   /* a tab of the browser: its page loads again */
    if (B.cur || B.tab !== btab) { if (site) openProjection(site); else openBrowser(undefined, false, btab); }
    if (DESK) DESK.browser.reload(S.route.wid || 'zero', browserTid(), btab);   /* named: a tab whose page is not on screen (the home over it) must not reload the pane shown before, a meeting floating */
    return;
  }
  if (!B.cur || B.cur.p.id !== id) { const p = projFind(shownThread(), id); return p && openProjection(p); }
  B.drawn = null;
  projector();
}
/* Expose: this place's projector goes to the window on another screen, where it was last. */
async function projExpose() {
  const t = shownThread(), place = projPlace();
  if (DESK && DESK.windows && !DESK.windows.expose) return alert(EXPOSE_OLD);
  if (!B.open || !DESK || !DESK.windows.expose) return;
  projRemember();
  projSetExposed(place, true, { wid: S.route.wid || 'zero', tid: t ? t.id : '', title: t ? t.title : (ws() ? ws().name : 'Swim') });
  const ok = await DESK.windows.expose();
  if (!ok) return projSetExposed(place, false);
  if (projAway()) { projAside(); projSend({ focus: true }); }
}
/* Bring back: the place's projector returns to the main window. The window follows what is left, or closes. */
async function projBack(place) {
  projSetExposed(place, false);
  const left = Object.keys(projExposedAll());
  if (DESK.windows.has('main')) DESK.windows.send('main', { back: true });
  if (!left.length) return DESK.windows.close('projector');
  const go = left.includes(projPlace()) ? projPlace() : left[0];
  location.hash = hashOfPlace(go);
  projRail();
}
/* The exposed window's left side: a tab per workspace, in its colour, and under it the threads exposed from it, each with
   a button that opens it in the main window (brought forward). Its width is the owner's, dragged at its edge (`projrailw`). */
function projRail() {
  const box = $('#projrail');
  if (PROJ_ROLE !== 'projector' || !box) return;
  const here = projPlace(), groups = new Map();
  for (const [place, i] of Object.entries(projExposedAll())) {
    if (!groups.has(i.wid)) groups.set(i.wid, []);
    groups.get(i.wid).push({ place, ...i, title: place === here && shownThread() ? shownThread().title : i.title });
  }
  const html = [...groups].map(([wid, items]) => {
    const w = (S.workspaces || []).find((x) => x.id === wid), on = items.some((x) => x.place === here);
    return `<div class="rg${on ? ' on' : ''}" style="--wc:${w ? pureOf(w.colour) : 'var(--mu)'}"><button class="rw" data-place="${esc((items.find((x) => x.place === here) || items[0]).place)}">${esc(w ? w.name : wid)}</button>`
      + items.map((x) => `<div class="rr"><button class="rt${x.place === here ? ' on' : ''}" data-place="${esc(x.place)}" title="${esc(x.title || '')}">${esc(x.title || 'Workspace')}</button>`
        + `<button class="ro" data-main="${esc(x.place)}" aria-label="Open in the main window" title="Open ${x.tid ? 'this thread' : 'this workspace'} in the main window">${ICON.msgs}</button></div>`).join('') + '</div>';
  }).join('');
  if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; }
  box.hidden = !html;
}
/* Pin a projection of the thread on screen as an artefact, or unpin it. */
async function projPin(id, on) {
  const t = shownThread();
  if (!t) return;
  await api(`/ws/${S.route.wid}/threads/${t.id}/projections/${encodeURIComponent(id)}/pin`, 'POST', { on });
  return thread(false);
}
/* The pin button: what is on screen becomes an artefact, or stops being one. The site in the browser and a file opened
   from a link are made projections of the thread first (`keep`). */
async function projPinShown() {
  const t = shownThread(), c = B.cur;
  if (!t) return;
  const keep = (body) => api(`/ws/${S.route.wid}/threads/${t.id}/artefacts`, 'POST', body);
  if (!c) {
    const site = DESK && B.tab.startsWith('p:') ? projections().find((p) => p.url && 'p:' + p.id === B.tab) : null;
    if (site) return projPin(site.id, !isArtefact(site, t));   /* a projected site in its tab: the projection itself */
    const url = browserAt(), art = artWith(t, 'url', url);
    if (art) return projPin(art.id, false);
    if (!url) return;
    await keep({ url, title: B.state.title || '' });
    return thread(false);
  }
  if (!projLocal(c.p)) return projPin(c.p.id, !isArtefact(c.p, t));
  const p = await keep({ file: c.p.file, dir: !!c.p.dir });
  fileTabClose(S.route.wid, t.id, c.p.id);   /* its tab is the artefact's now */
  B.cur = { wid: S.route.wid, tid: t.id, p };
  return thread(false);
}
/* Bookmarks (swim/bookmarks.py): the bookmark icon on each tab, shown on hover, keeps what the tab shows in the knowledge
   base, `bookmarks/`, as a pointer: the browser's page where the owner is now, a projected address or file, a file opened
   from a link. Filled once bookmarked, and then a click opens the bookmark in Knowledge. Where Knowledge is on.
   B.marks: each workspace's bookmarks ({url, path, name}), asked once, asked again after a save. */
B.marks = {};
const markSame = (u) => String(u || '').trim().replace(/\/+$/, '');
function marksOf(wid) {
  if (B.marks[wid] === undefined) {
    B.marks[wid] = null;   /* asked once: drawn again when it answers */
    api(`/ws/${wid}/bookmarks`).then((list) => { B.marks[wid] = list; projector(); }).catch(() => { B.marks[wid] = []; });
  }
  return B.marks[wid] || [];
}
/* The bookmark a tab's content is saved as (its file's name in the knowledge base), or ''. p: the tab's projection, none for the browser. */
/* The browser's tab shows the site's favicon (desktop/main.js reads it, as a data address), else the globe. */
/* The browser's tab is named as the others are: after what it shows, the page's title, else its host; a new tab when empty. */
function browserName() {
  const s = B.state || {}, url = s.url && s.url !== 'about:blank' ? s.url : '';
  if (!url) return 'New tab';
  if (s.title && s.title !== url) return s.title;
  try { return new URL(url).host || url; } catch { return url; }
}
function browserIcon() {
  const i = B.state && B.state.icon;
  return /^data:image\//.test(i || '') && B.state.url && B.state.url !== 'about:blank' ? `<img class="fav" src="${esc(i)}" alt="">` : PIC.browser;
}

/* A tab that is not on screen: the favicon its page had when it last was. */
const tabIcon = (key) => (/^data:image\//.test(B.icons[key] || '') ? `<img class="fav" src="${esc(B.icons[key])}" alt="">` : PIC.browser);

function tabMarked(p) {
  const all = marksOf(S.route.wid || 'zero');
  const url = p ? p.url : browserAt(), file = p && (projLocal(p) ? p.file : p.source);
  const b = all.find((x) => (url && markSame(x.url) === markSame(url)) || (file && x.path === file));
  return (b && b.name) || (p && p.saved) || '';
}
function tabMark(p) {
  if (!partOn(ws(), 'knowledge') || (p ? p.none || p.dir || p.src || (!projLocal(p) && !shownThread()) : !DESK || !browserAt())) return '';
  const at = tabMarked(p), id = p ? p.id : '';
  return at ? `<span class="x mk on" data-mark="${esc(id)}" data-at="${esc(at)}" role="button" aria-pressed="true" aria-label="Bookmarked" title="Bookmarked in Knowledge as ${esc(at)}. Click to open it there">${PIC.bookmark}</span>`
    : `<span class="x mk" data-mark="${esc(id)}" role="button" aria-pressed="false" aria-label="Bookmark" title="Bookmark">${PIC.bookmark}</span>`;
}
async function tabMarkClick(el) {
  if (el.dataset.at) return go(`${base()}/knowledge/${encodeURIComponent(el.dataset.at)}`);
  const wid = S.route.wid || 'zero', t = shownThread(), id = el.dataset.mark;
  const p = id ? (B.cur && B.cur.p.id === id ? B.cur.p : projFind(t, id)) : null;
  el.style.pointerEvents = 'none';
  if (!p) { const url = browserAt(); if (url) await api(`/ws/${wid}/bookmarks`, 'POST', { url, title: B.state.title || '' }); }
  else if (projLocal(p)) await api(`/ws/${wid}/bookmarks`, 'POST', { file: p.file, tid: t ? t.id : '', title: p.title });
  else await api(`/ws/${wid}/threads/${t.id}/projections/${encodeURIComponent(p.id)}/promote`, 'POST');
  delete B.marks[wid];
  return p && !projLocal(p) ? thread(false) : projector();
}
/* The dock's button: the projector opens on the thread's last projection, or on the browser. */
function toggleProjector() {
  if (projAway()) return projSend({ focus: true });   /* it is on another screen: brought forward */
  if (B.open) return closeProjector();
  const last = projections().reverse().find((p) => !(p.url && DESK));
  return last ? openProjection(last) : DESK ? openBrowser() : projEmpty();   /* no browser and nothing projected: the empty projector */
}
const canProject = () => !!DESK || projections().length > 0
  ;
/* Draw the projector as it stands. Called when it opens and on every refresh: only what changed is redrawn. */
function projector() {
  if (!B.open) return;
  browserSeat();
  const t = shownThread(), list = projections();
  if (B.cur) {   /* a projection belongs to its thread: leaving the thread puts it away */
    const p = (t ? t.id : '') === B.cur.tid && S.route.wid === B.cur.wid ? projFind(t, B.cur.p.id) : null;
    if (!p) { B.cur = null; B.noBrowser = false; if (!DESK) return closeProjector(); }
    else B.cur.p = projLive(t, p) || p;
  }
  const c = B.cur, shows = (p) => (c ? c.p.id === p.id : !!DESK && !!p.url && B.tab === 'p:' + p.id);   /* a projected site shows in its own tab of the browser */
  if (!c && DESK && B.tab.startsWith('p:') && !list.some((p) => shows(p))) browserTab(browserTabs()[0].id);   /* its projection is gone: back on the browser's own */
  projRemember();
  projRail();
  if (typeof AN === 'object' && AN.on && AN.where !== (c ? c.p.id : '')) return annotateOff();   /* another tab: annotate.js draws again */
  const r = (id, what) => `<span class="x r" data-refresh="${esc(id)}" role="button" aria-label="Refresh ${esc(what)}" title="Refresh">${PIC.refresh}</span>`;   /* shown on hover */
  const x = (id, what) => r(id, what) + `<span class="x" data-close="${esc(id)}" role="button" aria-label="Close ${esc(what)}" title="Close tab">×</span>`;
  const bon = (b) => !c && B.tab === b.id;   /* the browser's own tabs: the one on screen says its page, the others what they held */
  const btab = (b) => { const name = bon(b) ? browserName() : b.title || 'New tab'; return `<button role="tab" class="${bon(b) ? 'on' : ''}" aria-selected="${bon(b)}" data-proj="${esc(b.id)}" title="${esc(name)}">${bon(b) ? browserIcon() : tabIcon(projPlace() + (b.id ? '#' + b.id : ''))}<span class="nm">${esc(name)}</span>${bon(b) ? tabMark(null) : ''}${x(b.id, 'this tab')}</button>`; };
  const tabs = (DESK && (!B.noBrowser || (!c && isBTab(B.tab))) ? browserTabs().map(btab).join('') : '')
    + [...(c && !c.p.none && !list.includes(c.p) ? [c.p] : []), ...list].map((p) => `<button role="tab" class="${shows(p) ? 'on' : B.fresh.has(p.id) ? 'fresh' : ''}" aria-selected="${shows(p)}" data-proj="${esc(p.id)}" title="${esc(p.title)}${B.fresh.has(p.id) ? ' (new)' : ''}">${PIC[kindOf(p)]}<span class="nm">${esc(p.title)}</span>${tabMark(p)}${isArtefact(p, t) ? `${r(p.id, p.title)}<span class="x pin" data-unpin="${esc(p.id)}" role="button" aria-label="Unpin ${esc(p.title)}" title="An artefact of this thread. Click to unpin it">${PIC.pin}</span>` : x(p.id, p.title)}</button>`).join('')
    + (DESK ? `<button id="projnew" aria-label="New browser tab" title="New tab (Cmd+T)">${pic('<path d="M12 5v14M5 12h14"/>')}</button>` : '')
    ;
  const held = !!projHeld();
  const site = !c && list.find((p) => shows(p));   /* a projected site on screen, in its tab */
  const pinned = c ? isArtefact(c.p, t) : site ? isArtefact(site, t) : !!artWith(t, 'url', browserAt());   /* on the browser: the site on screen */
  const acts = (!t || (c ? c.p.none || c.p.src : !DESK || !browserAt()) ? '' : `<button id="projpin" class="${pinned ? 'on' : ''}" aria-pressed="${pinned}" aria-label="${pinned ? 'Unpin this artefact' : 'Pin as an artefact'}" title="${pinned ? 'An artefact of this thread. Click to unpin it' : `Pin ${c ? '' : 'this site '}as an artefact: a central piece of this thread, always shown beside it`}">${PIC.pin}</button>`)
    + (!c && DESK && browserHeld() ? (browserHeld().own ? `<span class="projheld" title="This thread's agent is using this page until its turn ends. What you click or type here changes its page under it">In use by the agent</span>`
      : `<a class="projheld" href="#/w/${esc(encodeURIComponent(S.route.wid || 'zero'))}/t/${esc(encodeURIComponent(browserHeld().tid))}" title="An agent is using this browser until its turn ends. What you click or type here changes its page under it">In use by ${esc(browserHeld().title)}</a>`) : '')
    + (!c || c.p.file || c.p.none ? '' : `<a href="${esc(projSrc(c))}" target="_blank" rel="noopener" title="Open it on its own">Open</a>`)
    + (typeof annotateActs === 'function' ? annotateActs() : '')   /* Annotate, on the browser (with its Console) or an HTML page (annotate.js) */
    + (PROJ_ROLE === 'projector' ? '<button id="projback" title="Show this projector in the main window again">Bring back</button>'
      : (screenCount > 1 && DESK && DESK.windows ? `<button id="projexpose" ${DESK.windows.expose ? 'title="Show this projector on another screen"' : `class="old" aria-disabled="true" title="${esc(EXPOSE_OLD)}"`}>${pic('<rect x="2.5" y="4" width="12" height="9" rx="1.5"/><rect x="9.5" y="9" width="12" height="9" rx="1.5"/>')}</button>` : '')
        + (held ? '' : '<button id="projclose" aria-label="Close the projector" title="Close">Close</button>'));   /* held open by an artefact */
  const bar = tabs + acts;
  if ($('#projbar').dataset.html !== bar) {
    $('#projtabs').innerHTML = tabs; $('#projacts').innerHTML = acts; $('#projbar').dataset.html = bar;
    $('#projtabs .on')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }
  $('#browserbar').hidden = $('#browserview').hidden = !!c;
  if (c) $('#browsernote').hidden = true;
  $('#projview').hidden = !c;
  if (typeof homeSync === 'function') homeSync();   /* the browser's home (browserhome.js) */
  if (typeof lockSync === 'function') lockSync();
  const key = c ? `${c.wid}/${c.tid}/${projIsMd(c.p) && c.p.source ? 'live:' + c.p.source : c.p.id}` : 'browser:' + paneKey();   /* a live text is one view, however often it is projected; the browser, one pane per tab */
  if (key === B.drawn) return;
  B.drawn = key;
  const box = $('#projview');
  box.innerHTML = ''; box.busy = null;
  if (!c) { if (DESK) { if (B.at !== paneKey()) B.state = {}; browserShow('', true); } return; }   /* back on the browser, where it was: this tab's own page */
  if (DESK) DESK.browser.hide();
  const kind = SHOWS.find((k) => k.test(c.p));
  box.dataset.kind = kind.name;
  Promise.resolve().then(() => kind.draw(box, c.p, projSrc(c))).catch((err) => { if (B.drawn === key) box.innerHTML = `<div class="pscroll mu">${esc(err.message)}</div>`; });
}
/* The cards under a reply: what it projected. A sound or a video plays right there, in the conversation; its
   button opens it in the projector too. The player is kept out of [data-proj], whose click opens the projector. */
const INLINE = { audio: (src) => `<audio controls preload="metadata" src="${src}"></audio>`,
  video: (src) => `<video controls preload="metadata" playsinline src="${src}"></video>` };
function projected(t, m) {
  const list = (m.projections || []).map((id) => (t.projections || []).find((p) => p.id === id)).filter(Boolean);
  if (!list.length) return '';
  const src = (p) => `/api/ws/${S.route.wid}/threads/${t.id}/projections/${encodeURIComponent(p.id)}`;
  const played = (p) => p.name && INLINE[kindOf(p)];
  const card = (p) => `<button type="button" class="file proj${isArtefact(p, t) ? ' art' : ''}" data-proj="${esc(p.id)}" title="${isArtefact(p, t) ? 'An artefact of this thread. ' : ''}Show it in the projector">
    ${p.name && kindOf(p) === 'image' ? `<img src="${src(p)}" alt="">` : PIC[kindOf(p)]}<span class="nm">${esc(p.title)}</span><small>${isArtefact(p, t) ? 'Artefact · ' : ''}${p.url ? 'Site' : esc(projExt(p).toUpperCase())}</small></button>`;
  const player = (p) => `<div class="pinline ${kindOf(p)}"><div class="phead">${PIC[kindOf(p)]}<span class="nm">${esc(p.title)}</span><small>${esc(projExt(p).toUpperCase())}</small>
    <button type="button" class="popen" data-proj="${esc(p.id)}" title="Show it in the projector">Projector</button></div>${played(p)(src(p))}</div>`;
  const cards = list.filter((p) => !played(p)), players = list.filter(played);
  return `${players.map(player).join('')}${cards.length ? `<div class="projs">${cards.map(card).join('')}</div>` : ''}`;
}
/* A reply that projects something while the owner watches opens the projector on it. */
function projectNew(t) {
  const n = (t.projections || []).length, was = B.count;
  B.count = { tid: t.id, n };
  /* an artefact pinned while the projector was closed (from another screen, or the thread read after arriving) opens it */
  if (!B.open && !projAway() && PS.place === projPlace() && projHeld()) openProjection(projHeld(), true);
  if (!(was && was.tid === t.id && n > was.n)) return;
  /* a reply projected something: shown at once, but never over what the owner is working in (a file they opened, a text
     they are editing or annotating: the view says so, `busy`). There its tab comes with a dot, to open when they like. */
  const p = t.projections[n - 1], view = $('#projview');
  if (B.open && B.cur && B.cur.tid === t.id && projLive(t, B.cur.p) === p) return;   /* the text on screen, projected again: it is live already */
  if (B.open && B.cur && (B.cur.p.file || (typeof view.busy === 'function' && view.busy()))) { B.fresh.add(p.id); return; }
  openProjection(p, true);
}
/* What the pane on screen says of its page (desktop/main.js `push`): its address, title, whether it loads. */
function browserState(s) {
  const blank = !s.url || s.url === 'about:blank';
  if (!blank) localStorage.setItem(s.place ? 'browser:' + s.place : browserKey(), s.url);   /* where that pane is, under its own name */
  if (s.place) {   /* and what its tab is called, for when another one shows */
    const [pl, tab = ''] = [s.place.split('#')[0], s.place.includes('#') ? s.place.slice(s.place.indexOf('#') + 1) : ''];
    if (s.icon) B.icons[s.place] = s.icon; else if (blank) delete B.icons[s.place];
    const kept = btabsRead(pl), b = kept.tabs.find((x) => x && x.id === tab);
    let title = blank ? '' : s.title && s.title !== s.url ? s.title : '';
    if (!blank && !title) { try { title = new URL(s.url).host; } catch { title = s.url; } }
    if (b && (b.title || '') !== title) { b.title = title; btabsKeep(kept.tabs, kept.on, pl); }
  }
  if (s.place && B.at && s.place !== B.at) return;   /* news of a pane left a moment ago: not the one on screen */
  B.state = s;
  if (document.activeElement !== $('#browserurl')) $('#browserurl').value = blank ? '' : s.url;
  $('#projector').classList.toggle('loading', !!s.loading);
  $('#projector [data-b="back"]').disabled = !s.back;
  $('#projector [data-b="forward"]').disabled = !s.forward;
  $('#projector [data-b="external"]').disabled = blank;
  $('#browsernote').hidden = !s.error || !!B.cur;
  $('#browsernote').textContent = s.error ? `This page did not load: ${s.error}.` : '';
  if (typeof lockSync === 'function') lockSync();   /* the lock speaks of the site on screen (lock.js) */
  if (typeof codesNear === 'function') codesNear(s);   /* a sign-in page: a code may be on its way (codes.js) */
  if (typeof profileDraw === 'function') profileDraw(s);   /* and the chip of the profile it shows (browserprofile.js) */
  if (B.open && !B.cur) projector();   /* and so does the pin */
}
function initProjector() {
  /* A middle click on a tab closes it, as in a browser. */
  $('#projtabs').onauxclick = (e) => { const b = e.button === 1 && e.target.closest('[data-proj]'); if (b) { e.preventDefault(); closeTab(b.dataset.proj); } };
  wheelSideways($('#projtabs'));
  $('#projtabs').onmousedown = (e) => { if (e.button === 1) e.preventDefault(); };   /* no autoscroll */
  $('#projbar').onclick = (e) => guard(async () => {
    const x = e.target.closest('[data-close]'), u = e.target.closest('[data-unpin]'), mk = e.target.closest('[data-mark]');
    if (x) return closeTab(x.dataset.close);
    if (mk) return tabMarkClick(mk);
    const rf = e.target.closest('[data-refresh]');
    if (rf) return projRefresh(rf.dataset.refresh);
    if (u) return projPin(u.dataset.unpin, false);
    const b = e.target.closest('button');
    if (!b) return;
    if (b.id === 'projnew') return newTab();
    if (b.id === 'projclose') return closeProjector();
    if (b.id === 'projpin') return projPinShown();
    if (b.id === 'projexpose') return projExpose();
    if (b.id === 'projback') return projBack(projPlace());
    if (b.dataset.proj !== undefined && isBTab(b.dataset.proj)) return openBrowser(undefined, false, b.dataset.proj);
    if (b.dataset.proj) return openProjection(projFind(shownThread(), b.dataset.proj));
  });
  /* The edge between the page and the projector: dragged, it sets how much room the projector takes (kept for next time). */
  const grip = $('#projgrip'), root = document.documentElement;
  const width = (w) => { const k = projWidthKey(S.route.wid); if (w) { root.style.setProperty('--pw', w + 'px'); localStorage.setItem(k, w); } else { root.style.removeProperty('--pw'); localStorage.setItem(k, 0); } place(); };   /* each workspace its own */
  grip.onpointerdown = (e) => { e.preventDefault(); grip.setPointerCapture(e.pointerId); document.body.classList.add('resizing'); };
  grip.onpointermove = (e) => { if (grip.hasPointerCapture(e.pointerId)) width(Math.round(Math.max(336, Math.min(window.innerWidth - 470, window.innerWidth - e.clientX - 8)))); };
  grip.onpointerup = grip.onpointercancel = () => document.body.classList.remove('resizing');
  grip.ondblclick = () => width(0);
  grip.onkeydown = (e) => {
    const step = { ArrowLeft: 40, ArrowRight: -40 }[e.key];
    if (step) { e.preventDefault(); width(Math.round(Math.max(336, Math.min(window.innerWidth - 470, $('#projector').getBoundingClientRect().width + 16 + step)))); }
  };
  $('#projrail').onclick = (e) => {
    const m = e.target.closest('[data-main]');
    if (m) return DESK && DESK.windows.send('main', { go: hashOfPlace(m.dataset.main), focus: true });
    const b = e.target.closest('[data-place]');
    if (b && b.dataset.place !== projPlace()) location.hash = hashOfPlace(b.dataset.place);
  };
  const rgrip = $('#projrailgrip'), rwidth = (w) => {
    if (w) { root.style.setProperty('--rw', w + 'px'); localStorage.setItem('projrailw', w); }
    else { root.style.removeProperty('--rw'); localStorage.removeItem('projrailw'); }
  };
  rwidth(+localStorage.getItem('projrailw') || 0);
  const rclamp = (w) => Math.round(Math.max(90, Math.min(window.innerWidth / 2, w)));
  rgrip.onpointerdown = (e) => { e.preventDefault(); rgrip.setPointerCapture(e.pointerId); document.body.classList.add('resizing'); };
  rgrip.onpointermove = (e) => { if (rgrip.hasPointerCapture(e.pointerId)) rwidth(rclamp(e.clientX - $('#projector').getBoundingClientRect().left)); };
  rgrip.onpointerup = rgrip.onpointercancel = () => document.body.classList.remove('resizing');
  rgrip.ondblclick = () => rwidth(0);
  rgrip.onkeydown = (e) => {
    const step = { ArrowLeft: -20, ArrowRight: 20 }[e.key];
    if (step) { e.preventDefault(); rwidth(rclamp($('#projrail').getBoundingClientRect().width + step)); }
  };
  window.addEventListener('storage', (e) => { if (e.key === 'projexposed') { projRail(); if (B.open) projector(); } });
  screensWatch();
  if (!DESK) return;
  /* no address: Cmd+T pressed in the browser itself. From the pilot: the page it opened, loaded there already, only shown
     (loading it again here, late, would take the agent back from where its clicks took it since). */
  DESK.browser.onWant((url, by) => (by === 'pilot' ? openBrowser(undefined, true, '') : url ? openBrowser(url) : newTab()));   /* an agent acts in its thread's first tab */
  DESK.browser.onState(browserState);
  new ResizeObserver(() => { if (B.open && !B.cur) DESK.browser.bounds(browserRect()); }).observe($('#browserview'));
  let was = false;
  new MutationObserver(() => {
    const now = covered();
    if (now === was) return;
    was = now;
    if (now) DESK.browser.hide();
    else if (B.open && !B.cur) browserShow('', true);
  }).observe(document.body, { childList: true });   /* an overlay is a child of the body, opened as it comes, gone with it */
  $('#browserbar').onsubmit = (e) => { e.preventDefault(); browserGo($('#browserurl').value); };
  $('#browserbar').onclick = (e) => { const b = e.target.closest('button[data-b]'); if (b) DESK.browser[b.dataset.b](); };
  if (typeof lockBind === 'function') lockBind();
  if (typeof profileBind === 'function') profileBind();
  $('#browserurl').onfocus = () => $('#browserurl').select();
  if (typeof initBrowserHome === 'function') initBrowserHome();
}
