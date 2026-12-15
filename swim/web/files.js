'use strict';
/* Files a conversation names, opened in the projector to read and edit (swim/files.py).

   md() marks the text that reads as a path (`.fpath`, core.js). Here each one is asked of the server once, for the
   place on screen (its thread's copy of the folder, then the workspace folder): one that leads somewhere becomes a
   link. A click opens it as a tab of the projector: a folder as an explorer beside an editor, a file in the editor,
   its folder's explorer folded away. The editor is a text area over its highlighted copy: no dependency. Cmd+S saves;
   a file changed on disk since it was opened is not overwritten. An edit not saved is kept while the page lives. */
const FILES = { known: new Map(), asking: false, drafts: {}, tabs: null };

/* ------------------------------------------------------------ the links */
const fileCtx = () => ({ wid: S.route.wid || 'zero', tid: S.route.page === 'thread' ? S.route.arg || '' : '' });
async function fileScan() {
  if (FILES.asking) return;
  const els = [...document.querySelectorAll('.fpath:not([data-st])')].filter((e) => !e.closest('#projector'));
  if (!els.length) return;
  const { wid, tid } = fileCtx(), at = `${wid}/${tid}|`;
  const ask = [...new Set(els.map((e) => e.dataset.path).filter((p) => !FILES.known.has(at + p)))];
  if (ask.length) {
    FILES.asking = true;
    try {
      const got = await api(`/ws/${wid}/files/which`, 'POST', { thread: tid, paths: ask });
      for (const p of ask) FILES.known.set(at + p, got[p] || null);
    } catch (err) { for (const p of ask) FILES.known.set(at + p, null); }
    finally { FILES.asking = false; }
    if (fileCtx().wid !== wid || fileCtx().tid !== tid) return fileScan();   /* the page moved on meanwhile */
  }
  for (const e of els) {
    const f = FILES.known.get(at + e.dataset.path);
    e.dataset.st = f ? 'ok' : 'no';
    if (f) { e.classList.add('fok'); e.title = `Open ${f.kind === 'dir' ? 'this folder' : 'this file'} in the projector: ${f.shown}`; e.setAttribute('role', 'link'); e.tabIndex = 0; }
  }
}
let fileScanSoon = 0;
new MutationObserver((ms) => {
  if (ms.every((m) => m.target.closest && m.target.closest('#projector'))) return;   /* the editor drawing itself */
  clearTimeout(fileScanSoon); fileScanSoon = setTimeout(fileScan, 150);
}).observe(document.body, { childList: true, subtree: true });
function fileClick(e) {
  const a = e.target.closest('.fpath.fok');
  if (!a || a.closest('#projector')) return;
  e.preventDefault();
  const { wid, tid } = fileCtx(), f = FILES.known.get(`${wid}/${tid}|${a.dataset.path}`);
  if (f) openFile(f);
}
document.addEventListener('click', fileClick);
document.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.matches && e.target.matches('.fpath.fok')) fileClick(e); });

/* ------------------------------------------------------------- the tabs
   A file opened is a tab of the place it was opened from (a thread, or a workspace's page), kept in this browser.
   The same objects are handed out each time: the projector tells its tabs apart by them. */
function fileTabsAll() {
  if (!FILES.tabs) { try { FILES.tabs = JSON.parse(localStorage.getItem('projfiles')) || {}; } catch { FILES.tabs = {}; } }
  return FILES.tabs;
}
const fileTabsSave = () => {
  const all = fileTabsAll(), keys = Object.keys(all);
  for (const k of keys.slice(0, Math.max(0, keys.length - 200))) delete all[k];
  localStorage.setItem('projfiles', JSON.stringify(all));
};
const fileTabs = (wid, tid) => fileTabsAll()[`${wid || 'zero'}/${tid || ''}`] || [];
function fileTabClose(wid, tid, id) {
  const all = fileTabsAll(), k = `${wid || 'zero'}/${tid || ''}`;
  all[k] = (all[k] || []).filter((p) => p.id !== id);
  if (!all[k].length) delete all[k];
  fileTabsSave();
}
function openFile(f, title) {
  const { wid, tid } = fileCtx(), all = fileTabsAll(), k = `${wid}/${tid}`, id = 'f:' + f.path;
  const name = title || f.path.replace(/\/+$/, '').split('/').pop() || f.path;
  let p = (all[k] || []).find((x) => x.id === id);
  if (!p) { p = { id, title: name, file: f.path, dir: f.kind === 'dir', shown: f.shown }; all[k] = [...(all[k] || []), p]; }
  p.line = f.line || null;
  fileTabsSave();
  B.drawn = '';   /* drawn again, to go to its line */
  openProjection(p);
}

/* ---------------------------------------------------------- highlighting
   A few rules per family of languages: comments, strings, numbers, keywords, and a key before `=` or `:`. */
const KW = new Set(('const let var function return if else for while do switch case break continue new class extends import from export '
  + 'default async await try catch finally throw typeof instanceof in of def lambda pass yield with as elif not and or is None True False '
  + 'null true false undefined self this raise except global nonlocal fn pub struct impl use mod match enum type interface package func '
  + 'go defer static void int float bool str echo then fi done esac local readonly').split(' '));
const LANGS = {
  c: { com: String.raw`\/\/[^\n]*|\/\*[\s\S]*?\*\/`, str: String.raw`"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\`(?:\\.|[^\`\\])*\`` },
  hash: { com: String.raw`#[^\n]*`, str: String.raw`"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'`, key: String.raw`^[ \t]*[\w.-]+(?=[ \t]*[=:](?!:))` },
  css: { com: String.raw`\/\*[\s\S]*?\*\/`, str: String.raw`"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'`, key: String.raw`[\w-]+(?=\s*:[^\n;{]*[;}\n])` },
  ml: { com: String.raw`<!--[\s\S]*?-->`, str: String.raw`"[^"\n]*"|'[^'\n]*'`, tag: String.raw`<\/?[\w:-]+|\/?>` },
  md: { com: String.raw`^#{1,6} [^\n]*`, str: String.raw`\`\`\`[\s\S]*?\`\`\`|\`[^\`\n]+\``, tag: String.raw`\[[^\]\n]*\]\([^)\n]*\)` },
  plain: { str: String.raw`"(?:\\.|[^"\\\n])*"` },
};
function langOf(name) {
  const n = name.toLowerCase(), ext = n.includes('.') ? n.split('.').pop() : '';
  if (/^\.?env(\..*)?$/.test(n) || /^(dockerfile|makefile|\.gitignore|\.dockerignore)$/.test(n)) return 'hash';
  if (/^(js|mjs|cjs|jsx|ts|tsx|json|jsonc|c|h|cc|cpp|hpp|java|kt|swift|go|rs|php|cs|scala|dart)$/.test(ext)) return 'c';
  if (/^(py|sh|bash|zsh|fish|rb|pl|yaml|yml|toml|ini|cfg|conf|r|properties|env|txt)$/.test(ext)) return ext === 'txt' ? 'plain' : 'hash';
  if (/^(css|scss|less)$/.test(ext)) return 'css';
  if (/^(html?|xml|svg|vue|svelte|plist)$/.test(ext)) return 'ml';
  if (/^(md|markdown)$/.test(ext)) return 'md';
  return 'plain';
}
const HL_RE = {};
function highlight(text, lang) {
  const L = LANGS[lang] || LANGS.plain;
  if (!HL_RE[lang]) {
    const parts = Object.entries({ com: L.com, str: L.str, key: L.key, tag: L.tag, num: String.raw`\b\d[\d_]*(?:\.\d+)?\b`, word: String.raw`\b[A-Za-z_]\w*\b` })
      .filter(([, v]) => v).map(([k, v]) => `(?<${k}>${v})`);
    HL_RE[lang] = new RegExp(parts.join('|'), 'gm');
  }
  const re = HL_RE[lang];
  re.lastIndex = 0;
  let out = '', at = 0, m;
  while ((m = re.exec(text))) {
    if (!m[0].length) { re.lastIndex++; continue; }
    const g = m.groups, cls = g.com ? 'c' : g.str ? 's' : g.key ? 'k' : g.tag ? 't' : g.num ? 'n' : g.word && KW.has(g.word) && lang !== 'md' && lang !== 'plain' ? 'w' : '';
    if (!cls) continue;
    out += esc(text.slice(at, m.index)) + `<span class="h${cls}">${esc(m[0])}</span>`;
    at = m.index + m[0].length;
  }
  return out + esc(text.slice(at)) + '\n';   /* the last line, even empty, takes its height */
}
const HL_MAX = 300000;   /* past this, the text is shown plain: highlighting at each key would lag */

/* ------------------------------------------------------------- the view */
const fapi = (wid, what, path) => api(`/ws/${wid}/files/${what}?path=${encodeURIComponent(path)}`);
const parentOf = (p) => p.replace(/\/[^/]+\/?$/, '') || '/';
function fileView(box, p) {
  const wid = B.cur.wid, tree = { root: p.dir ? p.file : parentOf(p.file), open: new Set(), lists: {} };
  const V = { file: null, stamp: null, saved: '', writable: true };
  box.innerHTML = `<div class="fx${p.dir ? ' tree' : ''}">
    <aside class="ftree"><div class="fthead"><button type="button" data-f="up" title="The folder above">↑</button><span class="nm"></span></div><div class="ftlist"></div></aside>
    <div class="fed">
      <div class="fhead"><button type="button" data-f="tree" title="Show or hide the explorer">${PIC.folder}</button><span class="fname mu"></span><span class="fstate mu"></span>
        <button type="button" data-f="reload" title="Read it again from the disk">Reload</button><button type="button" class="pill" data-f="save" title="Save (⌘S)" disabled>Save</button></div>
      <div class="fcode"><div class="fgut" aria-hidden="true"></div><div class="fwrap"><pre class="fhl" aria-hidden="true"></pre><textarea class="fta" spellcheck="false" autocapitalize="off" autocomplete="off" wrap="off"></textarea></div></div>
      <div class="fnote mu"></div>
    </div></div>`;
  const $f = (s) => box.querySelector(s), ta = $f('.fta'), hl = $f('.fhl'), gut = $f('.fgut');
  const note = (s) => { $f('.fnote').textContent = s || ''; $f('.fnote').hidden = !s; };
  let lang = 'plain', frame = 0;
  const paint = () => {
    frame = 0;
    const text = ta.value;
    hl.innerHTML = text.length > HL_MAX ? esc(text) + '\n' : highlight(text, lang);
    const n = text.split('\n').length;
    if (+gut.dataset.n !== n) { gut.dataset.n = n; gut.textContent = Array.from({ length: n }, (_, i) => i + 1).join('\n'); }
    sync();
    const dirty = V.file && text !== V.saved;
    $f('.fstate').textContent = !V.file ? '' : !V.writable ? 'Read only' : dirty ? 'Edited' : 'Saved';
    $f('[data-f="save"]').disabled = !dirty || !V.writable;
    if (V.file) { if (dirty) FILES.drafts[V.file] = { text, stamp: V.stamp }; else delete FILES.drafts[V.file]; }
  };
  const sync = () => { hl.style.transform = `translate(${-ta.scrollLeft}px, ${-ta.scrollTop}px)`; gut.style.transform = `translateY(${-ta.scrollTop}px)`; };
  ta.oninput = () => { if (!frame) frame = requestAnimationFrame(paint); };
  ta.onscroll = sync;
  const toLine = (line) => {
    if (!line) return;
    const lines = ta.value.split('\n'), i = Math.min(line, lines.length) - 1, from = lines.slice(0, i).reduce((a, l) => a + l.length + 1, 0);
    ta.focus(); ta.setSelectionRange(from, from + lines[i].length);
    const h = parseFloat(getComputedStyle(ta).lineHeight) || 20;
    ta.scrollTop = Math.max(0, i * h - ta.clientHeight / 3); sync();
  };
  async function load(path, line) {
    if (V.file && ta.value !== V.saved && V.file !== path && !confirm(`${V.file.split('/').pop()} has changes not saved. Leave them? They are kept until the page reloads.`)) return;
    note('');
    const f = await fapi(wid, 'read', path);
    V.file = f.path; V.writable = f.writable; lang = langOf(f.name);
    $f('.fname').textContent = f.path.startsWith(tree.root + '/') ? f.path.slice(tree.root.length + 1) : f.name;
    $f('.fname').title = f.path;
    if (f.text === null) { V.file = null; ta.value = ''; ta.disabled = true; note(`${f.name} cannot be edited here. ${f.why}`); paint(); return; }
    const draft = FILES.drafts[f.path];
    V.saved = f.text; V.stamp = f.stamp;
    ta.disabled = false; ta.readOnly = !f.writable;
    ta.value = draft ? draft.text : f.text;
    if (draft && draft.stamp !== f.stamp) note('This file changed on disk while you were editing it. Reload to drop your changes and read it again.');
    paint(); ta.scrollTop = 0; ta.scrollLeft = 0; sync();
    toLine(line);
    drawTree();
  }
  async function save() {
    if (!V.file || ta.value === V.saved) return;
    try {
      const r = await api(`/ws/${wid}/files/read`, 'PUT', { path: V.file, text: ta.value, stamp: V.stamp });
      V.saved = ta.value; V.stamp = r.stamp; note('');
    } catch (err) { note(err.message); }
    paint();
  }
  ta.onkeydown = (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') { e.preventDefault(); save(); return; }
    if (e.key === 'Tab' && !e.metaKey && !e.ctrlKey && !e.altKey) {   /* a tab in the text, not to the next field */
      e.preventDefault();
      const unit = /\n\t/.test(V.saved) ? '\t' : '  ';
      document.execCommand('insertText', false, unit);   /* keeps undo */
    }
  };
  /* The explorer: the folders open lazily, the file being edited marked. */
  async function list(path) {
    if (!tree.lists[path]) tree.lists[path] = await fapi(wid, 'list', path);
    return tree.lists[path];
  }
  async function drawTree() {
    const rows = [];
    const walk = async (path, depth) => {
      for (const e of (await list(path)).entries) {
        const on = tree.open.has(e.path);
        rows.push(`<button type="button" class="fti${e.dir ? ' d' : ''}${e.path === V.file ? ' on' : ''}" data-p="${esc(e.path)}" data-d="${e.dir ? 1 : ''}" style="padding-left:${8 + depth * 14}px" title="${esc(e.name)}">`
          + `<span class="ar">${e.dir ? (on ? '▾' : '▸') : ''}</span>${e.dir ? PIC.folder : PIC.file}<span class="nm">${esc(e.name)}</span></button>`);
        if (e.dir && on) await walk(e.path, depth + 1);
      }
    };
    try { await walk(tree.root, 0); } catch (err) { rows.push(`<div class="mu fti">${esc(err.message)}</div>`); }
    $f('.fthead .nm').textContent = tree.root.split('/').pop() || tree.root;
    $f('.fthead .nm').title = tree.root;
    $f('.ftlist').innerHTML = rows.join('') || '<div class="mu fti">Empty folder</div>';
  }
  box.querySelector('.fx').onclick = (e) => guard(async () => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.f === 'tree') return box.querySelector('.fx').classList.toggle('tree');
    if (b.dataset.f === 'save') return save();
    if (b.dataset.f === 'reload') { if (V.file) { delete FILES.drafts[V.file]; const f = V.file; V.file = null; tree.lists = {}; await load(f); } else { tree.lists = {}; await drawTree(); } return; }
    if (b.dataset.f === 'up') { tree.open.add(tree.root); tree.root = parentOf(tree.root); return drawTree(); }
    if (b.dataset.p) {
      if (b.dataset.d) { tree.open.has(b.dataset.p) ? tree.open.delete(b.dataset.p) : tree.open.add(b.dataset.p); return drawTree(); }
      return load(b.dataset.p);
    }
  });
  note('');
  if (p.dir) { ta.disabled = true; drawTree(); note('Pick a file in the explorer.'); paint(); }
  else load(p.file, p.line).catch((err) => note(err.message));
}
