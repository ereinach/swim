'use strict';

/* ------------------------------------------------ knowledge and principles */
/* Knowledge is two panes: a narrow tree of every markdown file on the left, the open file on the right.
   The tree holds the knowledge base (`clients/acme.md`) and the workspace folder's own files, routed with
   a leading slash (`/docs/VISION.md`). Folders remember being closed while the page is open. */
const KB = { closed: new Set(), q: '', find: '', asked: 0, scroll: 0 };
function mdTree(files, href, open, depth, key) {
  const root = { dirs: {}, files: [] };
  files.forEach((f) => {
    const parts = f.path.split('/');
    let node = root;
    parts.slice(0, -1).forEach((d) => { node = node.dirs[d] ||= { dirs: {}, files: [] }; });
    node.files.push({ ...f, base: parts[parts.length - 1] });
  });
  const walk = (node, depth, key) => Object.keys(node.dirs).sort((a, b) => a.localeCompare(b)).map((d) => folderRow(key + d + '/', d, depth, walk(node.dirs[d], depth + 1, key + d + '/'))).join('')
    + node.files.map((f) => {
      const on = href(f.path) === open;
      return `<button class="trow" style="--depth:${depth}" data-go="${base()}/knowledge/${encodeURIComponent(href(f.path))}" title="${esc(f.summary ? f.path + ' · ' + f.summary : f.path)}" ${on ? 'aria-current="page"' : ''}><span class="nm">${esc(f.base)}</span></button>`;
    }).join('');
  return walk(root, depth, key);
}
const folderRow = (key, label, depth, inner, note = '') => `<details class="tdir" data-key="${esc(key)}" ${KB.closed.has(key) ? '' : 'open'}>
  <summary class="trow" style="--depth:${depth}"><i class="chev"></i><span class="nm">${esc(label)}</span>${note}</summary>${inner}</details>`;
async function knowledge() {
  const wid = S.route.wid, name = S.route.arg;
  const [kb, docs] = await Promise.all([api(`/ws/${wid}/knowledge`), api(`/ws/${wid}/docs`).catch(() => null)]);
  const folder = ws().path.split('/').filter(Boolean).pop() || ws().path;
  const empty = (t) => `<div class="trow mu" style="--depth:1"><span class="nm">${t}</span></div>`;
  const tree = `<nav class="ktree ${KB.q ? 'searching' : ''}" aria-label="Files">
      <input class="field ksearch" type="search" placeholder="Search the text of every file" aria-label="Search in Knowledge" spellcheck="false" autocomplete="off" value="${esc(KB.q)}">
      <div class="kresults" aria-live="polite"></div>
      <div class="kfiles">
      <div class="label">Knowledge base</div>
      ${kb.length ? mdTree(kb.map((f) => ({ ...f, path: f.name })), (p) => p, name, 0, 'kb:') : ''}
      ${kb.some((f) => f.name.startsWith('bookmarks/')) ? '' : folderRow('kb:bookmarks/', 'bookmarks', 0, empty('Bookmark a tab of the projector.'))}
      <button class="trow new" data-go="${base()}/knowledge/new" data-layer="ctrl" data-key="n" ${name === 'new' ? 'aria-current="page"' : ''}><span class="nm">+ New file</span></button>
      <div class="trow mu kdrophint"><span class="nm">or drop files here</span></div>
      <div class="label" style="padding-top:18px" title="${esc(ws().path)}">${esc(folder)}/</div>
      ${!docs ? `<div class="trow mu"><span class="nm" style="white-space:normal">Could not list the folder's files. If Swim was just updated, restart it in <a href="#/admin">Settings</a>.</span></div>`
        : docs.length ? mdTree(docs, (p) => '/' + p, name, 0, 'ws:') : empty('No markdown files.')}
      </div>
    </nav>`;
  const frame = (right) => {
    const was = $('.ktree');   /* the tree is drawn again with each file: it keeps where it was scrolled to */
    if (was) KB.scroll = was.scrollTop;
    $('#main').innerHTML = `<div class="kpage ${name === undefined ? '' : 'open'}">${tree}<div class="page stack">${right}</div></div>`;
    $('.ktree').scrollTop = KB.scroll;
    $('.ktree').onscroll = (e) => { KB.scroll = e.target.scrollTop; };
    $('#main').querySelectorAll('.ktree details').forEach((d) => {
      d.ontoggle = () => { KB.closed[d.open ? 'delete' : 'add'](d.dataset.key); };
    });
    dropInto($('.kpage'), wid, name);
    kbSearchBind(wid, name);
    /* a bookmark picked in the tree opens its address in the projector too */
    $('.ktree').addEventListener('click', (e) => { const r = e.target.closest('.trow[data-go]'); if (r) KB.go = decodeURIComponent(r.dataset.go.split('/knowledge/')[1] || ''); });
  };
  if (name === undefined) {
    return frame(`<div class="head" style="padding-bottom:8px"><h1>Knowledge</h1></div>
      <div class="note">What is known about this project. The knowledge base is the agent's: it reads it, and keeps its research there in folders by subject. Drop documents anywhere on this page to add them, or on a folder to put them in it. The files of the workspace folder can be read and edited here too.</div>
      <div class="note">Your bookmarks are in <code>bookmarks/</code>: the bookmark icon on a projector tab (on hover) saves what the tab shows there, as a pointer to its address or file. Pick one to open it.</div>
      <div class="mu kpick">Pick a file on the left.</div>
      <div><button id="khistall" title="Every change to the knowledge base: who made it, what it changed, and Undo">History of changes</button></div>`);
    if ($('#khistall')) $('#khistall').onclick = () => kbHistory(wid, 'knowledge', 'Knowledge base', () => knowledge());
  }
  /* A knowledge base file (`clients/acme.md`) or, with a leading slash, a file of the workspace
     folder (`/docs/VISION.md`), saved straight into the folder. Text opens rendered; Edit edits it. */
  const isNew = name === 'new', inFolder = name.startsWith('/'), shown = inFolder ? name.slice(1) : name;
  const ext = (shown.match(/\.[^./]+$/)?.[0] || '').toLowerCase();
  const isText = isNew || inFolder || ['.md', '.txt', '.csv', '.json'].includes(ext);
  const enc = (n) => n.split('/').map(encodeURIComponent).join('/');
  const kpath = (n) => inFolder ? `/ws/${wid}/docs/${enc(shown)}` : `/ws/${wid}/knowledge/${enc(n)}`;
  let text = isNew || !isText ? '' : (await api(kpath(name))).text;
  const raw = `/api${kpath(name)}?raw=1`;
  /* a bookmark (bookmarks.py): a pointer to a page, whose address opens in the projector; or to a file, opened there too */
  const mark = !inFolder && name.startsWith('bookmarks/') && ext === '.md' ? ((m) => m ? m[1] || m[2] || m[3] : '')(text.match(/^(?:<(\S+)>|\[[^\]\n]*\]\((?:<([^>\n]+)>|(\S+))\))$/m)) : '';
  const markOpen = (a) => (a.startsWith('/') ? openFile({ path: a, kind: 'file' }) : a.startsWith('swim:') ? showSource(a) : openBrowser(a));
  if (mark && KB.go === name) markOpen(mark);
  KB.go = '';
  const show = (editing) => {
    const acts = editing
      ? `${isNew ? '' : '<button id="cancel" data-layer="ctrl" data-key="c">Cancel</button>'}<button class="pill" id="save" data-layer="ctrl" data-key="s">Save</button>`
      : `${mark ? '<button class="pill" id="kopen" title="Open this page in the projector">Open</button>' : ''}<button id="ask" data-layer="ctrl" data-key="h">Edit in a thread</button>${inFolder ? '' : '<button id="khist" title="Who changed this file, what changed, and Undo">History</button>'}${inFolder ? '' : '<button class="adv hard" id="del">Delete</button>'}${isText ? '<button class="pill" id="edit" data-layer="ctrl" data-key="e">Edit</button>' : `<a class="pill" href="${raw}" target="_blank" rel="noopener">Open</a>`}`;
    /* Markdown is drawn here; any other file as the projector draws its kind (SHOWS, projector.js): a page, a PDF,
       a table, a spreadsheet, a Word document, an image, a sound… */
    const viewer = !editing && !(ext === '.md' || inFolder) && SHOWS.find((k) => k.test({ name: shown, title: shown }));
    const body = editing ? '<textarea class="field" id="text" aria-label="Content"></textarea>'
      : viewer ? `<div class="kshow ${viewer.name}" id="kshow"></div>`
      : `<div class="msg"><div class="body doc">${md(text) || '<span class="mu">Empty.</span>'}</div></div>`;
    frame(`<div class="head" style="padding-bottom:0"><button class="kback" data-go="${base()}/knowledge">All files</button>
        ${isNew ? '<input class="field" id="name" aria-label="File name" placeholder="file-name.md or folder/file-name.md" style="flex:1 1 240px">' : `<h2 class="kname" title="${esc(shown)}">${esc(shown)}</h2>`}
        <div class="inline">${acts}</div></div>
      ${inFolder && editing ? `<div class="note">In the workspace folder: saving writes it there directly, not on a thread's branch.</div>` : ''}
      ${body}`);
    if (editing) {
      $('#text').value = text;
      $(isNew ? '#name' : '#text').focus();
      if (!isNew) $('#cancel').onclick = () => show(false);
      $('#save').onclick = () => guard(async () => {
        const n = isNew ? $('#name').value.trim() : name;
        if (!n) return $('#name').focus();
        const r = await api(kpath(n), 'PUT', { text: $('#text').value });
        if (isNew) return go(`${base()}/knowledge/${encodeURIComponent(r.name)}`);
        text = $('#text').value;
        show(false);
      });
      return;
    }
    if (KB.find) {   /* opened from a search: the find bar looks for its words in the file */
      const q = KB.find;
      KB.find = '';
      if (!viewer) requestAnimationFrame(() => { FIND.q = q; findOpen('.kpage > .page'); });
    }
    if (viewer) {
      const box = $('#kshow');
      Promise.resolve(viewer.draw(box, { name: shown, title: shown }, raw))
        .catch((err) => { if (box.isConnected) box.innerHTML = `<div class="pscroll mu">${esc(err.message)}</div>`; });
    }
    if (isText) $('#edit').onclick = () => show(true);
    if (mark) $('#kopen').onclick = () => markOpen(mark);
    if ($('#khist')) $('#khist').onclick = () => kbHistory(wid, `knowledge/${name}`, shown, () => knowledge());   /* kbhistory.js */
    $('#ask').onclick = () => {
      S.draft = inFolder ? `Edit \`${shown}\` in the workspace folder: ` : `About the knowledge file \`${shown}\`: `;
      go(`${base()}/new`);
    };
    if (!inFolder) $('#del').onclick = () => guard(async () => {
      if (!confirm(`Delete ${shown}? It goes from the knowledge base (its history keeps it).`)) return;
      await api(kpath(name), 'DELETE');
      go(`${base()}/knowledge`);
    });
  };
  show(isNew);
}
/* Search: the box at the top of the tree looks for the words typed in the text of every file (kbsearch.py) and
   shows the files that hold them all in the tree's place, best first, each with its title and the lines that say them.
   A pick opens the file with the find bar on its words. The search stays while the page is open; Esc clears it. */
function kbSearchBind(wid, open) {
  const input = $('.ksearch'), nav = $('.ktree');
  let wait;
  const run = async () => {
    const q = KB.q.trim(), asked = ++KB.asked;
    nav.classList.toggle('searching', !!q);
    if (!q) return void ($('.kresults').innerHTML = '');
    const hits = await api(`/ws/${wid}/knowledge-search?q=${encodeURIComponent(q)}`).catch((e) => ({ error: e.message }));
    if (asked !== KB.asked || !$('.kresults')) return;   /* a newer search, or the owner left */
    $('.kresults').innerHTML = hits.error ? `<div class="trow mu"><span class="nm">${esc(hits.error)}</span></div>` : kbHits(hits, open);
  };
  input.oninput = () => { KB.q = input.value; clearTimeout(wait); wait = setTimeout(run, 120); };
  input.onkeydown = (e) => {
    if (e.key === 'Escape' && input.value) { e.preventDefault(); e.stopPropagation(); input.value = KB.q = ''; run(); }
    else if (e.key === 'Enter') { e.preventDefault(); $('.kresults .khit')?.click(); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); $('.kresults .khit')?.focus(); }
  };
  $('.kresults').onclick = (e) => { const h = e.target.closest('.khit'); if (h) KB.find = h.dataset.find || ''; };
  $('.kresults').onkeydown = (e) => {
    const all = [...document.querySelectorAll('.kresults .khit')], i = all.indexOf(document.activeElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); (all[i + (e.key === 'ArrowDown' ? 1 : -1)] || (e.key === 'ArrowUp' ? input : null))?.focus(); }
  };
  if (KB.q) run();
}
const kbMarked = (l) => {
  let out = '', at = 0;
  for (const [a, b] of l.marks || []) { out += esc(l.text.slice(at, a)) + `<mark>${esc(l.text.slice(a, b))}</mark>`; at = b; }
  return out + esc(l.text.slice(at));
};
function kbHits(hits, open) {
  if (!hits.length) return '<div class="trow mu"><span class="nm">No file holds all these words.</span></div>';
  return `<div class="label">${hits.length === 40 ? 'The 40 best files' : hits.length === 1 ? '1 file' : hits.length + ' files'}</div>` + hits.map((h) => {
    const file = h.path.split('/').pop(), dir = h.path.slice(0, -file.length);
    return `<button class="khit" data-go="${base()}/knowledge/${encodeURIComponent(h.name)}" data-find="${esc(h.find)}" ${h.name === open ? 'aria-current="page"' : ''} title="${esc((h.name.startsWith('/') ? 'In the workspace folder: ' : '') + h.path)}">
      <span class="kh-name">${esc(file)}${h.name.startsWith('/') ? ' <span class="mu">· folder</span>' : ''}</span>
      ${dir ? `<span class="kh-dir mu">${esc(dir)}</span>` : ''}
      ${h.title && h.title !== file ? `<span class="kh-title">${esc(h.title)}</span>` : ''}
      ${h.lines.map((l) => `<span class="kh-line mu">${kbMarked(l)}</span>`).join('')}
    </button>`;
  }).join('');
}
/* Files dropped on the Knowledge page go into the knowledge base: into the folder they are dropped
   on, else at its top. The chat in the bottom panel still takes drops as attachments. */
function dropInto(page, wid, open) {
  const target = (e) => e.target.closest?.('.ktree details[data-key^="kb:"]');
  const mark = (d) => {
    page.querySelectorAll('.kinto').forEach((x) => x.classList.remove('kinto'));
    if (d) d.querySelector(':scope > summary').classList.add('kinto');
  };
  page.ondragover = (e) => {
    if (!dragsFiles(e)) return;
    e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = 'copy';
    page.classList.add('kdrop'); mark(target(e));
  };
  page.ondragleave = (e) => { if (!page.contains(e.relatedTarget)) { page.classList.remove('kdrop'); mark(null); } };
  page.ondrop = (e) => {
    if (!dragsFiles(e)) return;
    e.preventDefault(); e.stopPropagation();
    F.drag = 0; dropping(false); page.classList.remove('kdrop');
    const d = target(e), folder = d ? d.dataset.key.slice(3).replace(/\/$/, '') : '';
    const files = [...e.dataTransfer.files];
    guard(async () => {
      let last = '';
      for (const f of files) {
        const res = await fetch(`/api/ws/${wid}/knowledge?folder=${encodeURIComponent(folder)}&name=${encodeURIComponent(f.name)}`,
          { method: 'POST', headers: { 'X-Swim': '1', 'Content-Type': f.type || 'application/octet-stream' }, body: f });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(`${f.name}: ${data.detail || res.statusText}`);
        last = data.name;
      }
      if (files.length === 1 && last) go(`${base()}/knowledge/${encodeURIComponent(last)}`);
      else if (S.route.page === 'knowledge' && S.route.arg === open) knowledge();
    });
  };
}
/* Principles: what this workspace stands for, given to its agents at the start of every turn. A tab of Preferences
   (prefs.js). The file is still .swim/doctrine.md, and the route /doctrine, so that workspaces made before the rename keep working. */
const principles = () => go(`${base()}/admin/principles`);   /* its old address */
const principlesTab = () => `<section class="stack"><div class="head" style="padding-bottom:0"><h2>Principles</h2><div class="inline"><button id="phist" title="Who changed the principles, what changed, and Undo">History</button><button class="pill" id="psave" data-layer="ctrl" data-key="s">Save</button></div></div>
    <div class="note">The principles of this workspace: its rules and what it stands for. They are given to the agent at the start of every turn, in every thread, and a new habit is checked against them.</div>
    <textarea class="field" id="ptext" aria-label="Principles" style="min-height:50vh"></textarea></section>`;
async function principlesBind(w) {
  const { text } = await api(`/ws/${w.id}/doctrine`);
  if (!$('#ptext')) return;   /* the owner moved on while it loaded */
  $('#ptext').value = text;
  $('#psave').onclick = () => guard(async () => { await api(`/ws/${w.id}/doctrine`, 'PUT', { text: $('#ptext').value }); $('#psave').textContent = 'Saved'; });
  $('#ptext').oninput = () => { $('#psave').textContent = 'Save'; };
  $('#phist').onclick = () => kbHistory(w.id, 'principles', 'Principles', () => principlesBind(w));   /* kbhistory.js */
}
