'use strict';
/* Annotate, in the projector: the owner points at a part of a page, says something about it, and it goes with the next
   message as an attachment. Two kinds of page: the browser's (desktop window only), where desktop/annotate.js does the
   pointing and describes what was picked; and an HTML page projected, which runs in a sandboxed frame, where the server put
   the same picker (swim/pick.js, with framepick.js) and this file asks it by postMessage (its picture is taken by the desktop
   window, `DESK.shot`, when there is one). Here the tray takes the comment, and the note and its picture are uploaded and put
   with the chat's documents (dock.js), one card for both. Enter in the tray adds it; Enter in the chat then sends.
   Annotate stays on for the next part until its button is clicked again or Escape is pressed. Console opens the
   browser page's DevTools. Holding Option does the same while it is held (`annotateOption`): the picker is on from the
   moment it is pressed alone, and off when it is let go, but for a part picked, whose tray stays until it is answered.
   `AN.where`: what is annotated, '' the browser, else the projection's id. */
const AN = { on: false, close: null, where: '', n: 0, wait: null, hold: false, held: false, timer: 0 };
/* The HTML page projected on screen, as a frame that holds the picker; null on anything else. */
const annoFrame = () => (B.cur && !B.cur.p.none && kindOf(B.cur.p) === 'page' && document.querySelector('#projview iframe[data-find-frame]')) || null;
const annoWhere = () => (B.cur ? B.cur.p.id : '');
const annotable = () => (B.cur ? !B.cur.p.none && kindOf(B.cur.p) === 'page' : !!(DESK && DESK.browser.pick));
function annotateActs() {
  if (!annotable()) return '';
  return (B.cur ? '' : '<button id="projconsole" title="Open this page\'s console (DevTools). Also Cmd+Option+I in the page">Console</button>')
    + `<button id="projannotate" class="${AN.on ? 'on' : ''}" aria-pressed="${AN.on}" title="${AN.on ? 'Stop annotating (Escape)' : 'Point at a part of the page and comment on it, for the agent'}">Annotate</button>`;
}

/* The note the agent reads: the comment first, then how to find the part (in the page and in the code), then context. */
function annotateMd(f, note, picture) {
  if (f.doc) return docNoteMd(f, note);   /* a note on a Markdown text (mdview.js) */
  const attrs = Object.entries(f.attrs || {}).map(([k, v]) => `${k}="${v}"`).join(' ');
  const lines = [
    `# Annotation on ${f.title || f.url}`, '', note || '(no comment)', '',
    `- Page: ${f.url}`,
    ...(f.projected ? [`- Projected in this thread's projector as “${f.projected}”: the file above is the one to change`] : []),
    `- Element: \`${f.selector}\``,
    f.path ? `- Inside: \`${f.path}\`` : '',
    `- Tag: \`<${f.tag}${attrs ? ' ' + attrs : ''}>\``,
    f.text ? `- Text: “${f.text}”` : '',
    (f.components || []).length ? `- Drawn by: ${f.components.map((c) => `${c.name || c.framework}${c.file ? ` (${c.file})` : ''}`).join(' < ')}` : '',
    f.rect ? `- Box: ${f.rect.width}×${f.rect.height} at (${f.rect.x}, ${f.rect.y}) of a ${f.viewport.width}×${f.viewport.height} viewport, scrolled to (${f.scroll.x}, ${f.scroll.y}). Context only: find it by the selector.` : '',
    picture ? `- Picture: ${picture}, attached with this note: the element outlined in yellow, with what surrounds it.` : '',
    '', '## HTML', '', '```html', f.html || '', '```',
  ].filter((x, i, all) => x !== '' || all[i - 1] !== '');
  const styles = Object.entries(f.styles || {}).filter(([, v]) => v && v !== 'none' && v !== 'normal' && v !== 'auto');
  if (styles.length) lines.push('', '## Computed styles', '', ...styles.map(([k, v]) => `- ${k}: ${v}`));
  if ((f.console || []).length) lines.push('', '## Console (its last warnings and errors)', '', ...f.console.map((c) => `- ${c.level}: ${c.message}${c.source ? ` (${c.source})` : ''}`));
  return lines.join('\n') + '\n';
}

async function annotateUpload(wid, name, body, type) {
  const res = await fetch(`/api/ws/${wid}/uploads?name=${encodeURIComponent(name)}`, { method: 'POST', headers: { 'X-Swim': '1', 'Content-Type': type }, body });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}
/* Put it with the chat's documents: one card, the note and its picture, sent together. */
async function annotateAttach(f, note) {
  /* in the projector's own window: the note goes with the main window's next message (web/windows.js) */
  /* in the projector's own window: the note goes with the next message of the thread the page belongs to, in the main
     window, which goes to that thread first (web/windows.js) */
  if (PROJ_ROLE === 'projector' && DESK.windows.has('main')) {
    const at = typeof B === 'object' && B.cur && B.cur.tid ? `#/w/${encodeURIComponent(B.cur.wid)}/t/${encodeURIComponent(B.cur.tid)}` : location.hash;
    DESK.windows.send('main', { annotate: [f, note], hash: at });
    return;
  }
  const wid = S.route.wid, stamp = new Date().toTimeString().slice(0, 8).replace(/:/g, '');
  const png = f.shot ? new Blob([Uint8Array.from(atob(f.shot), (c) => c.charCodeAt(0))], { type: 'image/png' }) : null;
  const label = note.replace(/\s+/g, ' ').trim().slice(0, 40) || f.selector;
  const item = { name: `Annotation: ${label}`, size: 0, type: 'text/markdown', preview: png ? URL.createObjectURL(png) : '' };
  F.files.push(item); drawFiles();
  f.item = item;   /* who asked may follow it: mdview.js keeps it in the margin, and knows it was sent by the name (`nid`) */
  try {
    const pic = png ? await annotateUpload(wid, `annotation-${stamp}.png`, png, 'image/png') : null;
    const doc = await annotateUpload(wid, `annotation-${f.nid || stamp}.md`, annotateMd(f, note, pic && pic.name), 'text/markdown');
    if (F.wid !== wid || !F.files.includes(item)) return;
    Object.assign(item, { id: doc.id, size: doc.size + (pic ? pic.size : 0), more: pic ? [pic.id] : [] });
  } catch (err) {
    F.files = F.files.filter((x) => x !== item);
    alert(`The annotation could not be attached: ${err.message}`);
  }
  drawFiles();
}

/* The tray under the address bar: what was picked, its picture, and the comment. Answers the comment, or null. */
function annotateTray(f) {
  const tray = $('#annotray');
  const what = `${f.tag}${f.attrs && f.attrs.id ? '#' + f.attrs.id : ''}${f.text ? ` “${f.text.slice(0, 60)}”` : ''}`;
  tray.innerHTML = `${f.shot ? `<img src="data:image/png;base64,${f.shot}" alt="">` : ''}
    <div class="antext"><div class="anwhat mu" title="${esc(f.selector)}">${esc(what)}</div>
    <textarea id="annote" rows="2" placeholder="What about it? Enter adds it to the message, Shift+Enter for a new line"></textarea>
    <div class="anacts"><button type="button" data-an="cancel">Cancel</button><button type="button" class="pill" data-an="ok">OK</button></div></div>`;
  tray.hidden = false;
  const box = $('#annote');
  box.focus();
  return new Promise((done) => {
    const end = (v) => { AN.close = null; tray.hidden = true; tray.innerHTML = ''; done(v); };
    AN.close = () => end(null);
    tray.onclick = (e) => { const b = e.target.closest('[data-an]'); if (b) end(b.dataset.an === 'ok' ? box.value.trim() : null); };
    box.onkeydown = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); end(null); }
      else if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); end(box.value.trim()); }
    };
  });
}

/* The picker of an HTML page projected: what the owner picked in it, with its picture when the desktop window can take
   one, or null (Escape in the page, Annotate turned off, the page gone). Described as the projection, not its address. */
async function framePick(frame) {
  const id = ++AN.n;
  frame.contentWindow.postMessage({ swimPick: { do: 'start', id } }, '*');
  const m = await new Promise((done) => { AN.wait = (x) => { if (x === null || x.id === id) { AN.wait = null; done(x); } }; });
  const f = m && m.picked;
  if (!f) return null;
  const p = B.cur.p, at = frame.getBoundingClientRect();
  f.shot = '';
  if (DESK && DESK.shot && m.crop && frame.isConnected) {
    const r = m.crop;
    f.shot = await DESK.shot({ x: at.left + r.x, y: at.top + r.y, width: Math.min(r.width, at.width - r.x), height: Math.min(r.height, at.height - r.y) }).catch(() => '');
  }
  frame.contentWindow?.postMessage({ swimPick: { do: 'clear' } }, '*');
  return Object.assign(f, { url: p.source || p.name || p.title, title: p.title, projected: p.title, console: [] });
}
if (typeof window === 'object') window.addEventListener('message', (e) => {
  const m = e.data && e.data.swimFrame;
  if (!m || !('picked' in m) || !AN.wait) return;
  const frame = annoFrame();
  if (frame && e.source === frame.contentWindow) AN.wait(m);
});

async function annotateLoop() {
  while (AN.on) {
    const frame = AN.where ? annoFrame() : null;
    if (AN.where && !frame) return annotateOff();
    const f = await (frame ? framePick(frame) : DESK.browser.pick());
    if (!AN.on) return;
    if (!f) return annotateOff();   /* Escape in the page, the page left, or the browser put away */
    const note = await annotateTray(f);
    if (!AN.on) return;
    if (note !== null && !chatMode()) alert('Open a thread to send an annotation.');
    else if (note !== null) { annotateAttach(f, note); $('#say').focus(); }   /* Enter there sends */
    if (AN.hold && !AN.held) return annotateOff();   /* Option let go while the tray was open: done */
  }
}
function annotateOn() {
  if (!annotable() || AN.on) return;
  AN.on = true; AN.where = annoWhere(); $('#projector').classList.add('annotating');
  if (AN.where) $('#projview').busy = () => AN.on;   /* a new projection waits behind a tab's dot (projector.js) */
  projector();
  annotateLoop().catch((err) => { annotateOff(); alert(err.message); });
}
function annotateOff() {
  AN.hold = false;
  if (!AN.on) return;
  AN.on = false; $('#projector').classList.remove('annotating');
  if (AN.close) AN.close();
  if (!AN.where) DESK.browser.unpick();
  else {
    const frame = annoFrame();
    if (frame) frame.contentWindow.postMessage({ swimPick: { do: 'stop' } }, '*');
    if (AN.wait) AN.wait(null);
  }
  projector();
}

/* On the document: this file loads before core.js, so `$` cannot be used at load time. */
document.addEventListener('click', (e) => {
  const b = e.target.closest && e.target.closest('#projacts button');
  if (!b) return;
  if (b.id === 'projconsole' && DESK) DESK.browser.devtools();
  if (b.id === 'projannotate') { if (AN.on) annotateOff(); else annotateOn(); AN.hold = false; }   /* clicked: on until clicked again */
});
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && AN.on && !AN.close && !e.defaultPrevented) annotateOff(); });

/* Option held: what it says, wherever it was pressed (Swim's page, a projected page through framepick.js, the browser pane
   through the desktop window): 'down' alone, 'up', or 'combo' (another key with it: Option+E is a letter, not Annotate).
   The picker starts once Option was held alone a moment (`OPTION_WAIT`), so typing an accent never shows it. In the main
   window, while the projector is on another screen, it goes to that window. */
const OPTION_WAIT = 150;
function annotateOption(state) {
  if (PROJ_ROLE === 'main' && typeof projAway === 'function' && projAway()) { DESK.windows.send('projector', { option: state }); return; }
  clearTimeout(AN.timer);
  if (state === 'down') {
    if (AN.held) return;
    AN.held = true;
    AN.timer = setTimeout(() => {
      if (!AN.held || AN.on || !B.open || !annotable()) return;
      annotateOn(); AN.hold = AN.on;
    }, OPTION_WAIT);
    return;
  }
  AN.held = false;
  if (AN.hold && AN.on && !AN.close) annotateOff();   /* let go before a part was picked; with the tray open, once it is answered */
}
const optionKey = (e) => {
  if (e.key === 'Alt' && !e.ctrlKey && !e.metaKey && !e.shiftKey) { if (!e.repeat) annotateOption(e.type === 'keydown' ? 'down' : 'up'); }
  else if (e.type === 'keydown' && AN.held) annotateOption('combo');
};
document.addEventListener('keydown', optionKey, true);
document.addEventListener('keyup', optionKey, true);
/* Let go while another app had the keys: the next move over Swim says so (not a blur: a click in the page or the pane takes the focus) */
document.addEventListener('mousemove', (e) => { if (AN.held && !e.altKey) annotateOption('up'); }, true);
if (typeof window === 'object') window.addEventListener('message', (e) => {   /* pressed in a projected page (framepick.js) */
  const m = e.data && e.data.swimFrame, frame = annoFrame();
  if (m && m.option && frame && e.source === frame.contentWindow) annotateOption(m.option);
});
if (DESK && DESK.browser && DESK.browser.onOption) DESK.browser.onOption((state) => annotateOption(state));   /* pressed in the browser pane */

