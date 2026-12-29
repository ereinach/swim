'use strict';

/* ------------------------------------------------------------ the quick bar
   A conversation with Zero's Main from anywhere (swim/quick.py, docs/COMMANDK.md). The desktop app shows this page
   in a floating window opened with Option+Space (desktop/quick.js); it works in a browser tab too, at /quick.
   - The box asks Zero. ⌘N talks instead (voice.js, with the same conversation), or Space in the empty box. Esc closes the bar.
   - Under the empty box, the bar's last conversations (quick.recent): one held by itself is taken up again here, one
     kept opens in the main window.
   - The window fits what the bar holds, up to most of the screen; the grip at its bottom resizes it (desktop/quick.js).
   - The conversation is a thread of Zero marked `quick`, shown nowhere else. Closed, it waits five minutes to be taken
     up again, then is archived in Zero. "Make it a thread" asks Zero's Main to start it in the workspace it is about.
   It loads the desktop page's renderers, as the phone's page does (m/mobile.js), and defines again what they call. */

S.models = S.models || { sources: [], other: [] };   /* thread.js reads it for the model menu of a reply */
const Q = { t: null, sending: false, open: false, files: [], drag: 0 };
const QD = window.swimDesktop && window.swimDesktop.quick;   /* the floating window, when the desktop app shows the bar */
const QBASE = '/ws/zero/quick';
/* In the phone's page, as its overlay (m/mobile.js, a two-finger swipe): closing, a thread and the voice are the phone page's */
const QIN = new URLSearchParams(location.search).get('in') === 'm' && window.parent !== window ? window.parent : null;
const QMAC = /Mac|iPhone|iPad/.test(navigator.platform);
const QLINES = 7;
const QHINT = 'Type to go to anything, or ask Zero · ↵ send · space or ⌘N talk · esc close';

/* What the renderers call and the bar has not loaded (as in m/mobile.js). */
const modelName = (id) => ((S.models && S.models.sources) || []).flatMap((x) => x.models).find((m) => m.id === id)?.name || id;
const fileSize = (n) => (n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB');
const isImage = (f) => /^image\/(png|jpe?g|gif|webp|avif)$/.test(f.type || '') || /\.(png|jpe?g|gif|webp|avif)$/i.test(f.name);
function attached(files) {
  if (!(files || []).length) return '';
  return `<div class="atts">${files.map((f) => `<a class="file" href="/api/ws/zero/uploads/${encodeURIComponent(f.id)}" target="_blank" rel="noopener">${ICON.file}<span class="nm">${esc(f.name)}</span></a>`).join('')}</div>`;
}
const CTX_WARN = 0.6, CTX_CAP = 200000;
const tokens = (n) => (n >= 1e6 ? +(n / 1e6).toFixed(1) + 'M' : Math.round(n / 1000) + 'k');
function ctxOf(c) {
  if (!c || !c.window || !c.used) return null;
  const frac = c.used / c.window;
  return { frac, pct: Math.round(frac * 100), warn: frac >= CTX_WARN || c.used >= CTX_CAP,
    text: `${tokens(c.used)} of ${tokens(c.window)} tokens of context (${Math.round(frac * 100)}%)` };
}
/* The box grows with what is typed, up to seven lines. */
function grow(el) {
  const lh = parseFloat(getComputedStyle(el).lineHeight) || 26;
  el.style.height = 'auto';
  el.style.height = Math.min(el.scrollHeight, Math.round(lh * QLINES)) + 'px';
  el.style.overflowY = el.scrollHeight > lh * QLINES + 1 ? 'auto' : 'hidden';
}
const shownThread = () => S.thread;
function openProjection() { if (Q.t) inSwim(`#/w/zero/t/${Q.t.id}`); }   /* the projector is the main window's */
function stale() { return false; }
function mailArchived() {}
function sendLabel() {}
function place() {}
async function load() {}
function composerInsert(text, replace = false) {
  const el = $('#say');
  el.value = replace ? text : (el.value ? el.value + ' ' : '') + text;
  grow(el); el.focus();
}

/* ------------------------------------------------------------------ drawing */
function route() { S.route = { page: 'thread', wid: 'zero', arg: Q.t ? Q.t.id : '' }; }
/* The window follows what the bar holds: the box alone, or the box over the conversation. It is told how tall the
   content is, not how tall the bar is now: the window may hold it shorter (scrolled) or taller (the owner's size). */
function natural() {
  const bar = $('#qbar'), body = $('#qbody');
  let h = bar.getBoundingClientRect().height;
  if (!body.hidden) {
    const cs = getComputedStyle(body);
    h += $('#msgs').offsetHeight + parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom) - body.clientHeight;
  }
  for (const list of [$('#qgo'), $('#qrecent')]) if (!list.hidden) h += list.scrollHeight - list.clientHeight;
  return Math.ceil(h) + 2;
}
let resizing = false;
function fit() {
  if (!QD || resizing) return;
  requestAnimationFrame(() => QD.size(natural(), !$('#qbody').hidden));
}
function draw() {
  route();
  const has = !!(Q.t && Q.t.messages.length);
  $('#qbody').hidden = !has;
  $('#qacts').hidden = !has;
  $('#qbar').classList.toggle('fill', has);
  $('#say').placeholder = has ? 'Reply to Zero' : 'Ask Zero · space to talk';
  if (!has) { $('#msgs').innerHTML = ''; $('#msgs').pieces = null; S.last = ''; }
  recentDraw();
  voiceComposer();
  fit();
}
/* Read the conversation and draw what changed. The renderers call it once an answer is sent. */
async function thread(fresh, given) {   /* given: the thread as the page holds it, changed by what its turn said (pulse.js) */
  if (!Q.t) return draw();
  if (given && given.id !== Q.t.id) return;
  const t = given || await api(`/ws/zero/threads/${Q.t.id}`);
  if (!Q.t || t.id !== Q.t.id) return;
  Q.t = S.thread = t;
  if (fresh) S.last = '';
  const { msgs, pieces } = threadParts(t);
  draw();
  if (msgs === S.last) return;
  const box = $('#qbody'), end = box.scrollTop + box.clientHeight >= box.scrollHeight - 80;
  if (!S.last.trim()) $('#msgs').pieces = null;
  S.last = msgs;
  const keep = typing();
  piecesDraw($('#msgs'), pieces);
  keep();
  const path = `/ws/zero/threads/${t.id}`;
  if ($('#stop')) $('#stop').onclick = () => guard(() => api(path + '/stop', 'POST'));
  if ($('#suggest')) $('#suggest').onclick = () => composerInsert($('#suggest').dataset.text, true);
  if (fresh || end) box.scrollTop = box.scrollHeight;
  fit();
}

/* ------------------------------------------------------------- the conversation */
/* The bar opens: the conversation closed less than five minutes ago comes back, else the box is empty. */
async function opened() {
  Q.open = true;
  api('/codes/watch', 'POST').catch(() => {});   /* signing in somewhere? a code shows at the top of Swim within seconds (codes.py) */
  const got = await api(QBASE + '/open', 'POST');
  Q.t = got.thread; S.thread = Q.t; S.last = '';
  await thread(true);
  $('#say').focus();
  recentLoad();
}
/* The bar closes: the conversation is held five minutes, then archived in Zero (quick.py). */
function closed() {
  Q.open = false;
  if (voiceLive()) SwimVoice.stop();
  if (Q.t) api(`${QBASE}/${Q.t.id}/close`, 'POST').catch(() => {});
}
function hide() {
  if (QIN && QIN.mQuickClose) { QIN.mQuickClose(); return; }
  if (QD) QD.hide(); else closed();
}
/* One conversation at a time: the one there is, or a new one, started with what was typed (or with nothing, to talk). */
async function ensure(text) {
  if (Q.t) return Q.t;
  Q.t = S.thread = await api(QBASE, 'POST', { text: text || '' });
  return Q.t;
}
async function send() {
  const el = $('#say'), text = el.value.trim();
  if ((!text && !Q.files.length) || Q.sending) return;
  if (Q.files.some((f) => !f.id)) return alert('Wait for the files to finish uploading.');
  Q.sending = true;
  goStop();
  $('#qhint').textContent = 'Sending to Zero…';   /* at once: the server may take a moment to answer */
  el.readOnly = true;
  const files = Q.files.map((f) => f.id);
  try {
    if (Q.t) await api(`/ws/zero/threads/${Q.t.id}/messages`, 'POST', { text, files });
    else Q.t = S.thread = await api(QBASE, 'POST', { text, files });
    el.value = ''; grow(el); clearFiles();
    await thread(true);
  } finally { Q.sending = false; el.readOnly = false; $('#qhint').textContent = QHINT; }
}
$('#qask').onsubmit = (e) => { e.preventDefault(); guard(send); };

/* ---------------------------------------------------------------- attachments
   Files pasted, dropped or picked (and folders: each file in it) go with the next message, uploaded to Zero's
   workspace as soon as they arrive, as in the thread's composer (dock.js). */
function drawFiles() {
  const box = $('#files');
  box.hidden = !Q.files.length;
  recentDraw();
  box.innerHTML = Q.files.map((f, i) => `<span class="file ${f.id ? '' : 'busy'}" title="${esc(f.name)}">
    ${f.preview ? `<img src="${f.preview}" alt="">` : ICON.file}<span class="nm">${esc(f.name)}</span><small>${f.id ? fileSize(f.size) : 'Uploading'}</small>
    <button type="button" data-unfile="${i}" aria-label="Remove ${esc(f.name)}">&times;</button></span>`).join('');
  box.querySelectorAll('[data-unfile]').forEach((b) => { b.onclick = () => { const [f] = Q.files.splice(+b.dataset.unfile, 1); if (f && f.preview) URL.revokeObjectURL(f.preview); drawFiles(); $('#say').focus(); }; });
  fit();
}
function clearFiles() { Q.files.forEach((f) => f.preview && URL.revokeObjectURL(f.preview)); Q.files = []; drawFiles(); }
/* list: File objects, each maybe with a relative path of its own (a folder's), kept in the name */
async function attach(list) {
  list = list.filter((f) => !DROP_SKIP.test(f.rel || f.webkitRelativePath || ''));
  if (list.length > DROP_MAX) { alert(`Only the first ${DROP_MAX} files were attached.`); list = list.slice(0, DROP_MAX); }
  for (const file of list) {
    const name = dropName(file);
    const item = { name, size: file.size, type: file.type, preview: isImage({ name, type: file.type }) ? URL.createObjectURL(file) : '' };
    Q.files.push(item); drawFiles();
    try {
      const res = await fetch(`/api/ws/zero/uploads?name=${encodeURIComponent(name)}`, {
        method: 'POST', headers: { 'X-Swim': '1', 'Content-Type': file.type || 'application/octet-stream' }, body: file });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || res.statusText);
      if (!Q.files.includes(item)) continue;   /* removed while it uploaded */
      Object.assign(item, { id: data.id, name: data.name, size: data.size });
    } catch (err) {
      Q.files = Q.files.filter((x) => x !== item);
      alert(`${name} could not be attached: ${err.message}`);
    }
    drawFiles();
  }
}
$('#say').addEventListener('paste', (e) => {
  const files = [...(e.clipboardData?.files || [])];
  if (files.length) { e.preventDefault(); attach(files); }   /* text pastes as usual */
});
document.addEventListener('paste', (e) => {   /* a screenshot pasted outside the box */
  if (e.target === $('#say')) return;
  const files = [...(e.clipboardData?.files || [])];
  if (files.length) { e.preventDefault(); attach(files); $('#say').focus(); }
});
const dragsFiles = (e) => [...(e.dataTransfer?.types || [])].includes('Files');
const dropping = (on) => $('#qbar').classList.toggle('dropping', on);
window.addEventListener('dragenter', (e) => { if (dragsFiles(e)) { Q.drag++; dropping(true); } });
window.addEventListener('dragleave', (e) => { if (dragsFiles(e)) { Q.drag = Math.max(0, Q.drag - 1); if (!Q.drag) dropping(false); } });
window.addEventListener('dragover', (e) => { if (dragsFiles(e)) { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; } });
window.addEventListener('drop', (e) => {
  if (!dragsFiles(e)) return;
  e.preventDefault(); Q.drag = 0; dropping(false);
  const files = dropFiles(e.dataTransfer);
  guard(async () => attach(await files)); $('#say').focus();
});
/* The + button: files; with Shift, a folder. ⌘U (Ctrl+U) too. */
function pick(folder) { const i = $(folder ? '#qdir' : '#qfile'); i.value = ''; i.click(); }
$('#qattach').onclick = (e) => pick(e.shiftKey);
$('#qattach').oncontextmenu = (e) => { e.preventDefault(); pick(true); };
for (const id of ['#qfile', '#qdir']) $(id).onchange = (e) => { attach([...e.target.files]); $('#say').focus(); };
document.addEventListener('keydown', (e) => {
  if ((QMAC ? e.metaKey : e.ctrlKey) && !e.altKey && e.code === 'KeyU') { e.preventDefault(); pick(e.shiftKey); }
});

/* ---------------------------------------------------------------------- go to
   Before a conversation starts, what is typed is also looked for across Swim (workspaces, threads, people, tasks,
   knowledge files; quick.find, no model). Enter opens the one chosen in the main window; ↑↓ choose, and the last
   line, or ⌘Enter, asks Zero. Once a conversation is on, the box only talks to Zero. */
const G = { items: [], sel: 0, seq: 0, timer: 0, busy: false, again: false };
const GO_WORDS = 6;   /* past six words it is a sentence for Zero: no name is that long, so nothing is looked for */
const G_KIND = { workspace: 'Workspace', thread: 'Thread', call: 'Call', person: 'Person', task: 'Task', file: 'File' };
const goOn = () => !$('#qgo').hidden;
/* One search at a time: while one runs, what is typed waits for it, then only the latest is looked for. A search
   per key, all at once, kept the server busy long enough to hold back the message sent with Enter. */
function goLook() {
  clearTimeout(G.timer);
  const q = $('#say').value.trim();
  if (!q || q.split(/\s+/).length > GO_WORDS || Q.sending || (Q.t && Q.t.messages.length)) { G.seq++; G.items = []; return goDraw(); }
  if (G.busy) { G.again = true; return; }
  G.timer = setTimeout(async () => {
    const seq = ++G.seq;
    G.busy = true;
    const got = await api(`${QBASE}/find?q=${encodeURIComponent(q)}`).catch(() => ({ found: [] }));
    G.busy = false;
    if (G.again) { G.again = false; return goLook(); }
    if (seq !== G.seq || $('#say').value.trim() !== q) return;   /* typed on, or sent, meanwhile */
    G.items = got.found; G.sel = 0; G.chosen = false;
    goDraw();
  }, 150);
}
/* Enter sent the message: what is being looked for no longer matters. */
function goStop() { clearTimeout(G.timer); G.seq++; G.again = false; G.items = []; G.chosen = false; goDraw(); }
function goDraw() {
  const q = $('#say').value.trim(), box = $('#qgo');
  box.hidden = !G.items.length;
  recentDraw();
  if (!G.items.length) { $('#qhint').textContent = QHINT; return fit(); }
  const rows = [...G.items.map((x) => ({ ...x })), { kind: 'ask', label: q }];
  G.sel = Math.max(0, Math.min(G.sel, rows.length - 1));
  box.innerHTML = rows.map((x, i) => `<li role="option" data-i="${i}" aria-selected="${i === G.sel}" data-kind="${x.kind}">
    <span class="k">${x.kind === 'ask' ? 'Ask Zero' : G_KIND[x.kind]}</span><span class="l">${esc(x.label)}</span>${x.sub ? `<small>${esc(x.sub)}</small>` : ''}</li>`).join('');
  $('#qhint').textContent = '↵ ask Zero · ↑↓ then ↵ open · esc close';
  fit();
}
function goPick(i) {
  const x = G.items[i];
  if (!x) return guard(send);   /* the last line: ask Zero */
  $('#say').value = ''; grow($('#say')); G.items = []; goDraw();
  inSwim(x.go);
}
$('#qgo').addEventListener('mousedown', (e) => {
  const li = e.target.closest('li[data-i]');
  if (!li) return;
  e.preventDefault(); goPick(+li.dataset.i);
});
$('#say').addEventListener('keydown', (e) => {
  const cmd = QMAC ? e.metaKey : e.ctrlKey;
  if (goOn() && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
    e.preventDefault();
    G.sel = (G.sel + (e.key === 'ArrowDown' ? 1 : -1) + G.items.length + 1) % (G.items.length + 1);
    G.chosen = true;
    return goDraw();
  }
  /* Space first, in the empty box: talk at once */
  if (e.key === ' ' && !e.isComposing && !e.repeat && !cmd && !e.altKey && !e.ctrlKey && !$('#say').value && !Q.files.length) {
    e.preventDefault();
    const s = voiceLive();
    if (!(s && Q.t && s.tid === Q.t.id)) guard(talk);
    return;
  }
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    if (goOn() && !cmd && G.chosen) return goPick(G.sel);   /* Enter opens a match only once one was chosen with ↑↓ */
    guard(send);
  }
});
$('#say').addEventListener('input', () => { grow($('#say')); goLook(); recentDraw(); fit(); });

/* --------------------------------------------------------------------- recent
   Under the empty box, the bar's last conversations. Taken up again here when the bar held it (archived by itself
   since: it comes back); a kept one is a thread of Zero now, opened in the main window. */
const QR = { items: [] };
async function recentLoad() {
  const got = await api(`${QBASE}/recent`).catch(() => ({ recent: [] }));
  QR.items = got.recent || [];
  recentDraw();
}
function recentDraw() {
  const box = $('#qrecent');
  const show = QR.items.length && !(Q.t && Q.t.messages.length) && !$('#say').value.trim() && !G.items.length && !Q.files.length;
  if (box.hidden && !show) return;
  box.hidden = !show;
  box.innerHTML = show ? QR.items.map((x, i) => `<li data-r="${i}" title="${x.kept ? 'Open it in Swim' : 'Take it up again'}">
    <span class="k">${esc(qago(x.updated))}</span><span class="l">${esc(x.title)}</span>${x.kept ? '<small>Kept in Zero · opens in Swim</small>' : ''}</li>`).join('') : '';
  fit();
}
function qago(when) {
  const m = Math.round((Date.now() - new Date(when).getTime()) / 60000);
  if (!(m >= 0)) return '';
  if (m < 60) return m <= 1 ? 'just now' : `${m} min ago`;
  if (m < 60 * 24) return `${Math.round(m / 60)} h ago`;
  return new Date(when).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}
$('#qrecent').addEventListener('mousedown', (e) => {
  const li = e.target.closest('li[data-r]'), x = li && QR.items[+li.dataset.r];
  if (!x) return;
  e.preventDefault();
  if (x.kept) return inSwim(`#/w/zero/t/${x.id}`);
  guard(async () => {
    if (voiceLive()) SwimVoice.stop();
    const got = await api(`${QBASE}/${x.id}/resume`, 'POST');
    Q.t = S.thread = got.thread; S.last = '';
    QR.items = QR.items.filter((y) => y.id !== x.id);
    await thread(true);
    $('#say').focus();
  });
});

/* ----------------------------------------------------------------------- grip
   The window is see-through, so it has no edge to drag: the grip at the bar's bottom resizes it (its right corner the
   width too). The size is the desktop app's to keep; a double click lets the bar fit what it holds again. */
if (QD && QD.resize) {
  const grip = $('#qgrip');
  grip.hidden = false;
  grip.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    grip.setPointerCapture(e.pointerId);
    resizing = true;
    const x0 = e.screenX, y0 = e.screenY, w0 = window.outerWidth, h0 = window.outerHeight;
    const wide = e.clientX > window.innerWidth - 24;   /* the corner: the width too */
    const move = (m) => QD.resize({ w: wide ? w0 + m.screenX - x0 : w0, h: h0 + m.screenY - y0 });
    const up = () => {
      grip.removeEventListener('pointermove', move);
      grip.removeEventListener('pointerup', up);
      grip.removeEventListener('pointercancel', up);
      resizing = false;
      QD.resize({ done: true });
      fit();
    };
    grip.addEventListener('pointermove', move);
    grip.addEventListener('pointerup', up);
    grip.addEventListener('pointercancel', up);
  });
  grip.addEventListener('dblclick', () => { QD.resize(null); fit(); });
}

/* ---------------------------------------------------------------------- voice */
/* The mic button, and ⌘N: talk with Zero in this conversation. voice.js calls this as the dock's composer. */
function voiceComposer() {
  const b = $('#qmic'), s = voiceLive(), on = !!(s && (s.call || (Q.t && s.tid === Q.t.id)));
  if (!b.innerHTML) {
    b.innerHTML = VOICE_MIC; b.onclick = () => guard(talk);
  }
  b.classList.toggle('on', on);
  b.title = on ? 'Hang up (⌘N)' : 'Talk (⌘N)';
  b.setAttribute('aria-label', on ? 'Hang up' : 'Talk');
  if (QD) QD.pin(on);   /* while the owner talks, the bar stays when they click elsewhere */
  /* what the voice is at, in the line under the conversation (the pill of the desktop page is not shown here) */
  $('#qhint').textContent = on ? [s.muted ? 'Muted' : VOICE_SAYS[s.state] || '', VOICE_UI.caption.slice(-120)].filter(Boolean).join(' · ') : QHINT;
}
async function talk() {
  if (QIN && QIN.voiceToggle) { QIN.mQuickClose?.(); return QIN.guard(QIN.voiceToggle); }   /* the phone's one voice, with its pill */
  /* the one voice: a conversation here is where the owner is when it opens */
  const here = Q.t && (Q.t.messages || []).length ? { workspace: 'zero', page: 'thread', arg: Q.t.id } : null;
  await ensure('');
  route();
  if (!S.thread) S.thread = Q.t;
  await voiceToggle();
  await thread(true);
}

/* -------------------------------------------------------------------- the rest */
/* A thread named in a reply opens in Swim's main window. */
function inSwim(hash) {
  if (QD) { QD.go(hash); return; }
  if (QIN) { QIN.location.hash = hash; QIN.mQuickClose?.(); return; }
  window.open('/' + hash, '_blank', 'noopener');
}
document.addEventListener('click', (e) => {
  const card = e.target.closest('a.across');   /* a thread Zero started in a project (across.js): read from Zero, in the main window */
  if (card) { e.preventDefault(); e.stopImmediatePropagation(); inSwim(card.getAttribute('href')); return; }
  const a = e.target.closest('[data-cite^="swim:thread/"]');
  if (!a) return;
  e.preventDefault(); e.stopImmediatePropagation();
  const [wid, tid] = a.dataset.cite.slice('swim:thread/'.length).split('#')[0].split('/');
  if (wid && tid) inSwim(`#/w/${wid}/t/${tid}`);
}, true);
$('#qopen').onclick = () => { if (Q.t) inSwim(`#/w/zero/t/${Q.t.id}`); };
$('#qnew').onclick = () => guard(async () => {
  if (voiceLive()) SwimVoice.stop();
  if (Q.t) await api(`${QBASE}/${Q.t.id}/close?done=true`, 'POST');
  Q.t = S.thread = null;
  draw();
  $('#say').focus();
  recentLoad();
});
$('#qkeep').onclick = () => guard(async () => {
  if (!Q.t) return;
  $('#qkeep').disabled = true;
  try { await api(`${QBASE}/${Q.t.id}/keep`, 'POST'); await thread(false); } finally { $('#qkeep').disabled = false; }
});
document.addEventListener('keydown', (e) => {
  const cmd = QMAC ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey;
  if (e.key === 'Escape' && !e.defaultPrevented) { e.preventDefault(); hide(); return; }
  if (cmd && !e.shiftKey && !e.altKey && e.code === 'KeyN') { e.preventDefault(); guard(talk); }
});
$('#qface').innerHTML = Life.face('Zero', { size: 22 });

/* The pulse (pulse.js) says what changed: the conversation is read again when it did. */
async function tick(here, only) {
  if (Q.t && Q.open && (!only || only.has(Q.t.id) || (Q.t.started || []).some((x) => only.has(x.id)))) await thread(false);   /* its own change, or one of a thread it started (its cards) */
}

S.dark = localStorage.getItem('mode') ? localStorage.getItem('mode') !== 'light' : matchMedia('(prefers-color-scheme: dark)').matches;
applyTheme(null);
if (QD) {
  QD.onOpen(() => guard(opened));
  QD.onHidden(closed);
}
pulseStart(tick);
if (!QD) guard(opened);   /* in the desktop app, the window says when it is shown (onOpen) */
