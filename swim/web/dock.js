'use strict';

/* ------------------------------------------------------------------ dock
   Two parts float together at the bottom of every page: the chat and the process panel.

   The chat is the one place to write to the agent. In a thread it is wide and sends a reply.
   Anywhere else in a workspace it is small, and what is typed there starts a thread. */
function chatMode() {
  const p = S.route.page;
  if (p === 'admin' || !ws()) return null;
  if (p === 'thread') return { wide: true, hint: 'Reply', label: 'Send' };
  if (p === 'mail') return { wide: true, hint: `Ask ${agentName()} about this email`, label: 'Start thread', quote: true };
  if (p === 'new') return { wide: true, hint: 'What do you want to do?', label: 'Start thread', parent: S.route.arg };
  return { wide: false, hint: 'Start a thread', label: 'Start thread' };
}
/* Outside a chat the chat part is small, until there is something in it: past three letters,
   or with a document attached, it opens to the width of a chat. */
const writing = () => $('#say').value.trim().length > 3 || F.files.length > 0;
function fitChat() {
  const m = chatMode(), wide = !!m && (m.wide || writing());
  if ($('#dock').classList.contains('wide') !== wide) { $('#dock').classList.toggle('wide', wide); place(); }
}
/* One draft per place, kept in this browser: each thread has its own reply, each new
   sub-thread its own message, and the rest of a workspace shares one "start a thread" draft. */
function draftKey() {
  const { page, wid, arg } = S.route;
  if (page === 'thread') return `draft:${wid}:t:${arg}`;
  if (page === 'new' && arg) return `draft:${wid}:new:${arg}`;
  return `draft:${wid}`;
}
function keepDraft(key, text) { if (!key) return; if (text.trim()) localStorage.setItem(key, text); else localStorage.removeItem(key); }
function chat(focus) {
  const m = chatMode();
  $('#chat').hidden = !m;
  $('#dock').classList.toggle('wide', !!m && (m.wide || writing()));
  place();
  if (!m) return;
  if (F.wid !== S.route.wid) { F.wid = S.route.wid; F.model = ''; F.effort = ''; F.agent = ''; }
  const key = draftKey();
  if (key !== F.key) { F.key = key; F.files = filesOf(key); drawFiles(); }   /* each place its own documents, as its own text */
  picker();
  if (typeof voiceComposer === 'function') voiceComposer(voiceCan());   /* voice.js: the Talk button */
  $('#say').placeholder = m.hint;
  $('#say').setAttribute('aria-label', m.hint);
  sendLabel();
  if (key !== S.dkey) { S.dkey = key; $('#say').value = localStorage.getItem(key) || ''; fitChat(); }
  if (S.draft && S.route.page === 'new') {   /* a pre-prompt, e.g. from "Edit in a thread" in Knowledge */
    $('#say').value = S.draft; S.draft = '';
    focus = true; fitChat();
  }
  grow($('#say'));
  if (focus && m.wide) { $('#say').focus(); $('#say').setSelectionRange($('#say').value.length, $('#say').value.length); }
}
/* The bottom panel spans the screen, less the workspace rail: it starts on the page's left
   edge and ends at the right margin. In a chat, the chat part is exactly as wide as the
   conversation above it; elsewhere it is small. The process panel takes the rest of the
   row, or goes above the chat when the conversation leaves no room beside it. */
/* The projector, beside Swim: what a thread shows, and the browser (see projector.js). */
initProjector();
const MEDIUM = 620;   /* a conversation narrower than this, beside the thread list, has the chat reach over the list */
function place() {
  const d = $('#dock');
  const innerWidth = window.innerWidth - (B.open ? $('#projector').getBoundingClientRect().width + 16 : 0);   /* the width Swim has */
  if (window.innerWidth <= 640) return d.classList.remove('fit', 'stack');   /* small screens: see style.css */
  const wide = d.classList.contains('wide'), conv = wide ? $('#main .conv') : null;
  let r = conv ? conv.getBoundingClientRect() : null;
  const page = wide && !r ? $('#main .page') : null;
  if (page) {   /* no conversation on this page: as wide as a thread's would be (.page padding, .conv max-width) */
    const p = page.getBoundingClientRect(), left = p.left + 24, width = Math.min(680, p.width - 24);
    r = { left, width, right: left + width };
  }
  /* Medium screens: beside the thread list the conversation is narrow, so the chat part reaches left over the list,
     whose end is lifted above it (thread.css, .tlist.under): New thread stays in sight. */
  const list = conv && S.tlist && $('#tlist'), lr = list && list.offsetWidth ? list.getBoundingClientRect() : null;
  const under = !!lr && r.width < MEDIUM;
  if (list) list.classList.toggle('under', under);
  if (under) r = { left: lr.left, width: r.right - lr.left, right: r.right };
  d.style.setProperty('--cl', (r ? r.left : $('#main').getBoundingClientRect().left + 40) + 'px');
  d.style.setProperty('--cw', (r ? r.width : Math.max(320, innerWidth / 3)) + 'px');   /* small: never under a third of the width Swim has */
  d.classList.add('fit');
  d.classList.toggle('stack', !!r && innerWidth - 16 - r.right - 8 < 260);
}
window.addEventListener('resize', place);
/* The page leaves room under its end for the chat, however tall the box grows: the last
   message can always be scrolled above it. At the end, the page stays at the end. */
new ResizeObserver(() => {
  const m = $('#main'), end = m.scrollTop + m.clientHeight >= m.scrollHeight - 40;
  m.style.paddingBottom = Math.max(136, $('#dockrow').offsetHeight + 56) + 'px';
  document.documentElement.style.setProperty('--dockh', $('#dockrow').offsetHeight + 'px');   /* .tlist.under ends above it */
  if (end) m.scrollTop = m.scrollHeight;
}).observe($('#dockrow'));
window.addEventListener('resize', () => $('#rail .list')?.onscroll?.());
new ResizeObserver(place).observe($('#main'));
/* While the agent works, a reply waits in the queue for the turn to end. Held down, cmd (ctrl
   elsewhere) makes it "Send immediately": the agent takes it in after its next tool call.
   Cmd+Shift makes it "Start in a new thread": a sub-thread that carries this conversation over (branchoff.py),
   whose first message is this one. Enter or a click sends it the way the label says. */
const NOW = { held: false, branch: false };
const nowKey = (e) => (MAC ? e.metaKey : e.ctrlKey);
function sendLabel() {
  const m = chatMode();
  if (!m) return;
  const busy = S.route.page === 'thread' && S.thread && S.thread.id === S.route.arg && S.thread.running;
  const inThread = S.route.page === 'thread';
  const label = inThread && NOW.branch ? 'Start in a new thread'
    : inThread && NOW.held ? 'Send immediately' : busy ? 'Add to queue' : m.label;
  /* Starting a thread has a small form too, the rocket alone, for when the chat is narrow (dock.css) */
  const b = $('#saysend'), html = label === 'Start thread' ? `${ICON.rocket}<span class="lb">${label}</span>` : esc(label);
  if (b.dataset.html !== html) { b.innerHTML = html; b.dataset.html = html; }
  b.setAttribute('aria-label', label); b.title = label;
  drawQueue();
}
/* The queue, as in Claude Code: the replies waiting for the turn to end, one numbered line each, in a card above the box.
   Hovered, a line offers: send now (the agent takes it in after its next tool call), edit (back into the box),
   delete, and a handle to drag it to another place in the queue. */
const QICON = {
  now: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M13 2.5 4.5 13.5H12l-1 8 8.5-11H12z"/></svg>',
  edit: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/></svg>',
  del: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/></svg>',
  grip: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><circle cx="9" cy="6" r="1.5"/><circle cx="15" cy="6" r="1.5"/><circle cx="9" cy="12" r="1.5"/><circle cx="15" cy="12" r="1.5"/><circle cx="9" cy="18" r="1.5"/><circle cx="15" cy="18" r="1.5"/></svg>',
};
function drawQueue() {
  if (typeof replyDraw === 'function') replyDraw();   /* reply.js: the messages and passages the next one answers */
  const t = S.route.page === 'thread' && S.thread && S.thread.id === S.route.arg && S.thread.running ? S.thread : null;
  const q = t ? t.messages.map((m, i) => ({ m, i })).filter(({ m }) => m.pending) : [];
  const html = q.map(({ m, i }) => `<li data-i="${i}"><div class="row">
    <span class="tx">${esc((m.commands || []).map((c) => '!!' + c + ' ').join('') + (m.text || '').replace(/\s+/g, ' ') || (m.files || []).map((f) => f.name).join(', '))}</span>${m.now ? '<small>at the next step</small>' : ''}
    <span class="acts">${m.now ? '' : `<button type="button" data-q="now" title="Send now" aria-label="Send now">${QICON.now}</button>`}<button type="button" data-q="edit" title="Edit" aria-label="Edit">${QICON.edit}</button><button type="button" data-q="del" title="Delete" aria-label="Delete">${QICON.del}</button>${q.length > 1 ? `<button type="button" class="grip" data-q="grip" title="Drag to change priority" aria-label="Drag to change priority">${QICON.grip}</button>` : ''}</span>
  </div></li>`).join('');
  const box = $('#queue');
  if (box.dataset.html === html) return;
  box.dataset.html = html; box.innerHTML = html; box.hidden = !q.length;
  place();
}
const queueAt = (path, method, body) => api(`/ws/${S.route.wid}/threads/${S.route.arg}/messages/${path}`, method, body);
$('#queue').onclick = (e) => { const b = e.target.closest('[data-q]'); if (!b || b.dataset.q === 'grip') return; const i = b.closest('li').dataset.i; guard(async () => {
  if (b.dataset.q === 'now') await queueAt(`${i}/now`, 'POST');
  else {
    const got = await queueAt(i, 'DELETE');
    if (b.dataset.q === 'edit') { const el = $('#say'); el.value = [got.text, el.value].filter((x) => x.trim()).join('\n\n'); grow(el); fitChat(); el.focus(); }
  }
  await thread(false);
}); };
/* Dragging a line by its handle: it goes above or below the line it is dropped on. */
const QD = { from: null };
$('#queue').onpointerdown = (e) => { const g = e.target.closest('.grip'); if (g) g.closest('li').draggable = true; };
$('#queue').ondragstart = (e) => { const li = e.target.closest('li'); QD.from = +li.dataset.i; li.classList.add('dragging'); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', ''); };
const queueMark = (li, e) => {
  $('#queue').querySelectorAll('li').forEach((x) => x.classList.remove('over-up', 'over-down'));
  if (!li || +li.dataset.i === QD.from) return null;
  const r = li.getBoundingClientRect(), down = e.clientY > r.top + r.height / 2;
  li.classList.add(down ? 'over-down' : 'over-up');
  return down;
};
$('#queue').ondragover = (e) => { if (QD.from === null) return; e.preventDefault(); e.dataTransfer.dropEffect = 'move'; queueMark(e.target.closest('li'), e); };
$('#queue').ondragend = () => { QD.from = null; $('#queue').querySelectorAll('li').forEach((x) => { x.draggable = false; x.classList.remove('dragging', 'over-up', 'over-down'); }); };
$('#queue').ondrop = (e) => {
  e.preventDefault(); e.stopPropagation();
  const li = e.target.closest('li'), from = QD.from, down = queueMark(li, e);
  if (from === null || down === null) return;
  const at = +li.dataset.i, to = (down ? at + 1 : at) - (from < at ? 1 : 0);   /* its place once taken out */
  if (to !== from) guard(async () => { await queueAt(`${from}/move`, 'POST', { to }); await thread(false); });
};
const holdNow = (e) => {
  const cmd = !!e && nowKey(e) && !e.altKey, held = cmd && !e.shiftKey, branch = cmd && e.shiftKey;
  if (held !== NOW.held || branch !== NOW.branch) { NOW.held = held; NOW.branch = branch; sendLabel(); }
};
window.addEventListener('keydown', holdNow);
window.addEventListener('keyup', holdNow);
window.addEventListener('blur', () => holdNow(null));
async function say(now, branch) {
  const m = chatMode(), el = $('#say'), text = el.value.trim(), wid = S.route.wid, key = S.dkey, list = F.files;
  if (!m || (!text && !F.files.length && !(typeof rpList === 'function' && rpList().length)) || $('#saysend').disabled) return;
  if (F.files.some((f) => !f.id)) return alert('Wait for the documents to finish uploading.');
  const files = F.files.flatMap((f) => [f.id, ...(f.more || [])]);   /* an annotation is a note and its picture (annotate.js) */
  $('#saysend').disabled = true;
  try {
    if (S.route.page === 'thread' && branch) {
      const t = await api(`/ws/${wid}/threads/${S.route.arg}/branch`, 'POST', { text: replyWith(text), files });
      replyClear();
      el.value = ''; grow(el); clearFiles(list); keepDraft(key, '');
      NOW.held = NOW.branch = false;
      go(`#/w/${wid}/t/${t.id}`);
      guardianLook(wid);
    } else if (S.route.page === 'thread') {
      const own = S.thread && S.thread.id === S.route.arg ? S.thread : null;   /* the answers its cards hold go along (held.js) */
      await api(`/ws/${wid}/threads/${S.route.arg}/messages`, 'POST', { text: heldWith(own, replyWith(text)), files, now: !!now && !!(own && own.running) });
      heldClear(own); replyClear();   /* reply.js */
      el.value = ''; grow(el); clearFiles(list); keepDraft(key, '');
      await thread(false);
      guardianLook(wid);   /* guardian.js */
    } else {
      const t = await api(`/ws/${wid}/threads`, 'POST', { text: m.quote && S.mailQuote ? `${text}\n\n${S.mailQuote}` : text, ...(m.quote ? { mail: S.route.arg } : {}), parent: m.parent, files, model: F.model, effort: F.effort, ...(m.parent ? {} : { agent: F.agent }) });
      el.value = ''; grow(el); clearFiles(list); keepDraft(key, ''); F.model = ''; F.effort = ''; F.agent = '';
      go(`#/w/${wid}/t/${t.id}`);
      guardianLook(wid);
    }
  } finally { $('#saysend').disabled = false; }
}
$('#chat').onsubmit = (e) => { e.preventDefault(); guard(() => say(NOW.held, NOW.branch)); };
onEnter($('#say'), (e) => guard(() => say(nowKey(e))));
$('#say').addEventListener('keydown', (e) => {   /* Cmd+Shift+Enter: onEnter leaves Shift+Enter to the new line */
  if (e.key === 'Enter' && e.shiftKey && nowKey(e) && !e.altKey && !e.isComposing && S.route.page === 'thread') {
    e.preventDefault(); guard(() => say(false, true));
  }
});
cmdAttach($('#say'), $('#cmdmenu'));   /* !! commands complete as they are typed (commands.js) */
$('#say').addEventListener('input', () => { fitChat(); keepDraft(S.dkey, $('#say').value); });

/* Documents pasted or dropped into the chat (a folder too: each file in it) go with the next message. Each is uploaded to the
   workspace as soon as it arrives, and the agent gets the path. While a file is dragged over the
   window, the chat says where to drop it. */
const F = { wid: '', key: '', files: [], lists: new Map(), model: '', effort: '', agent: '', drag: 0, menu: false };
/* The documents waiting for the next message are a place's, as its text is (draftKey): a thread keeps its own when the owner
   goes to another thread or workspace and back, and after a reload. F.files is the list of the place on screen; F.lists holds
   every place's, in memory while they upload, and in this browser (`files:<key>`) once uploaded. An upload finishes into the
   list it was put in, wherever the owner went meanwhile. */
function filesOf(key) {
  if (!F.lists.has(key)) {
    let kept = [];
    try { kept = JSON.parse(localStorage.getItem(`files:${key}`) || '[]'); } catch (e) { kept = []; }
    F.lists.set(key, (Array.isArray(kept) ? kept : []).filter((f) => f && f.id));
  }
  return F.lists.get(key);
}
function keepFiles() {
  for (const [key, list] of F.lists) {
    const done = list.filter((f) => f.id).map(({ id, name, size, type, more }) => ({ id, name, size, type, ...(more && more.length ? { more } : {}) }));
    if (done.length) localStorage.setItem(`files:${key}`, JSON.stringify(done)); else localStorage.removeItem(`files:${key}`);
  }
}
const filed = (item) => [...F.lists.values()].some((list) => list.includes(item));   /* still waiting in some place's box */
function unfile(item) {
  for (const list of F.lists.values()) { const i = list.indexOf(item); if (i >= 0) list.splice(i, 1); }
  if (item.preview) URL.revokeObjectURL(item.preview);
}
const fileSize = (n) => (n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB');
const isImage = (f) => /^image\/(png|jpe?g|gif|webp|avif)$/.test(f.type || '') || /\.(png|jpe?g|gif|webp|avif)$/i.test(f.name);
function attached(files) {
  if (!(files || []).length) return '';
  return `<div class="atts">${files.map((f) => `<a class="file" href="/api/ws/${S.route.wid}/uploads/${encodeURIComponent(f.id)}" target="_blank" rel="noopener" title="${esc(f.name)}"
    data-att="${esc(f.id)}" data-name="${esc(f.name)}" data-size="${f.size || 0}">
    ${isImage(f) ? `<img src="/api/ws/${S.route.wid}/uploads/${encodeURIComponent(f.id)}" alt="">` : ICON.file}<span class="nm">${esc(f.name)}</span><small>${fileSize(f.size || 0)}</small></a>`).join('')}</div>`;
}
function drawFiles() {
  const box = $('#files');
  box.hidden = !F.files.length;
  const up = (id) => `/api/ws/${F.wid || S.route.wid}/uploads/${encodeURIComponent(id)}`;
  /* its picture: while it uploads, the file in the page; then the upload (an annotation's is its second file, `more`) */
  const thumb = (f) => f.preview || (f.id && isImage(f) ? up(f.id) : f.more && f.more[0] && /\.png$/i.test(f.more[0]) ? up(f.more[0]) : '');
  box.innerHTML = F.files.map((f, i) => `<span class="file ${f.id ? '' : 'busy'}" title="${esc(f.name)}"${f.id || f.preview ? ` data-pend="${i}"` : ''}>
    ${thumb(f) ? `<img src="${thumb(f)}" alt="">` : ICON.file}<span class="nm">${esc(f.name)}</span><small>${f.id ? fileSize(f.size) : 'Uploading'}</small>
    <button type="button" data-unfile="${i}" aria-label="Remove ${esc(f.name)}">&times;</button></span>`).join('');
  box.querySelectorAll('[data-unfile]').forEach((b) => { b.onclick = () => { const f = F.files[+b.dataset.unfile]; if (f) unfile(f); drawFiles(); $('#say').focus(); }; });
  /* a click on one opens it above the box (attachments.js): its picture at once, a document once it is uploaded */
  F.files.forEach((f) => { f.src = f.id ? up(f.id) : f.preview || ''; });
  attPending(F.files, box);
  keepFiles();
  fitChat(); place();
}
/* Empties a place's box (the one on screen by default): a message that went takes its own, wherever the owner is now. */
function clearFiles(list = F.files) { list.splice(0).forEach((f) => f.preview && URL.revokeObjectURL(f.preview)); drawFiles(); }
async function attach(list) {
  const wid = S.route.wid;
  if (!chatMode() || !list.length) return;
  if (list.length > DROP_MAX) alert(`Only the first ${DROP_MAX} files were attached.`);
  for (const file of list.slice(0, DROP_MAX)) {
    const name = dropName(file);
    const item = { name, size: file.size, type: file.type, preview: isImage({ name, type: file.type }) ? URL.createObjectURL(file) : '' };
    F.files.push(item); drawFiles();
    try {
      const res = await fetch(`/api/ws/${wid}/uploads?name=${encodeURIComponent(name)}`, {
        method: 'POST', headers: { 'X-Swim': '1', 'Content-Type': file.type || 'application/octet-stream' }, body: file });
      const data = await res.json().catch(() => ({}));
      if (res.status === 405) throw new Error('this Swim is older than the page. Click "Restart Swim" in Settings, then try again.');
      if (!res.ok) throw new Error(data.detail || res.statusText);
      if (!filed(item)) continue;   /* removed while it uploaded */
      Object.assign(item, { id: data.id, name: data.name, size: data.size });
    } catch (err) {
      unfile(item);
      alert(`${name} could not be attached: ${err.message}`);
    }
    drawFiles();
  }
}
$('#say').addEventListener('paste', (e) => {
  const files = [...(e.clipboardData?.files || [])];
  if (files.length) { e.preventDefault(); attach(files); }   /* text pastes as usual */
});
document.addEventListener('paste', (e) => {   /* a screenshot pasted anywhere outside a field */
  if (inField() || $('#chat').hidden) return;
  const files = [...(e.clipboardData?.files || [])];
  if (files.length) { e.preventDefault(); attach(files); $('#say').focus(); }
});
const dragsFiles = (e) => [...(e.dataTransfer?.types || [])].includes('Files');
const dropping = (on) => $('#chat').classList.toggle('dropping', on && !$('#chat').hidden);
window.addEventListener('dragenter', (e) => { if (!dragsFiles(e)) return; F.drag++; dropping(true); });
window.addEventListener('dragleave', (e) => { if (!dragsFiles(e)) return; F.drag = Math.max(0, F.drag - 1); if (!F.drag) dropping(false); });
window.addEventListener('dragover', (e) => { if (!dragsFiles(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = $('#chat').hidden ? 'none' : 'copy'; });
window.addEventListener('drop', (e) => {
  if (!dragsFiles(e)) return;
  e.preventDefault();   /* never let the browser open the file in place of Swim */
  F.drag = 0; dropping(false);
  if ($('#chat').hidden) return;
  const files = dropFiles(e.dataTransfer);   /* a folder: each file in it, named by its path */
  guard(async () => attach(await files)); $('#say').focus();
});

/* The model the next message goes to. "Auto" sends no model, so Claude Code picks one for the
   subscription (and moves to a lighter one near the limits); a model can be picked instead. In a
   thread the pick is saved on the thread; elsewhere it goes with the thread it starts.
   In a thread the button also shows how much of the model's context the session fills. There is
   no official point where answers degrade: they do so gradually as the context grows ("context
   rot"), and 60 % is the usual rule of thumb to start fresh, so past it the ring becomes a warning.
   The rule was made on 200k windows. Degradation follows the number of tokens more than the share of
   the window, so on a large window (1M) the warning also comes past CTX_CAP tokens, whichever is first. */
const CTX_WARN = 0.6, CTX_CAP = 200000;
function ctxOf(c) {
  if (!c || !c.window || !c.used) return null;
  const frac = c.used / c.window;
  return { frac, pct: Math.round(frac * 100), warn: frac >= CTX_WARN || c.used >= CTX_CAP,
    text: `${tokens(c.used)} of ${tokens(c.window)} tokens of context (${Math.round(frac * 100)}%)` };
}
/* The same, small, in an inbox row. */
/* How many messages the thread holds, yours and the agents'. */
function countBadge(n) {
  if (!n) return '';
  const label = `${n} message${n === 1 ? '' : 's'}`;
  return `<span class="msgb" title="${label}" aria-label="${label}">${ICON.msgs}<span class="cond">${n}</span></span>`;
}
/* What the thread has projected: a click on the row opens the thread, where the projector shows them. */
function projBadge(n) {
  if (!n) return '';
  const label = `${n} projection${n === 1 ? '' : 's'}`;
  return `<span class="msgb" title="${label}" aria-label="${label}">${ICON.proj}<span class="cond">${n}</span></span>`;
}
function ctxBadge(context) {
  const c = ctxOf(context);
  if (!c) return '';
  return `<span class="ctxb ${c.warn ? 'warn' : ''}" title="${esc(c.text + (c.warn ? '. Answers may lose track of earlier details' : ''))}">${c.warn ? ICON.warn : ring(c.frac, 12)}<span class="cond">${c.pct}%</span></span>`;
}
const tokens = (n) => (n >= 1e6 ? +(n / 1e6).toFixed(1) + 'M' : Math.round(n / 1000) + 'k');
const shownThread = () => (S.route.page === 'thread' && S.thread && S.thread.id === S.route.arg ? S.thread : null);
function inherited() {
  const w = ws();
  if (!w) return '';
  return w.model || w.model_source ? w.model || '' : (S.settings.preferences || {}).model || '';
}
/* Effort: how long the model thinks before it answers (Claude Code's --effort). Saved like the model. */
const EFFORT = { low: 'Low', medium: 'Medium', high: 'High', xhigh: 'Extra high', max: 'Max' };
function picker() {
  const box = $('#pickwrap');
  if (!box || $('#chat').hidden) return;
  const t = shownThread(), pick = t ? t.model || '' : F.model, base = inherited();
  const list = ((S.models.sources || [])[0] || {}).models || [];
  const k = ctxOf(t && t.context), c = k && t.context;
  const frac = k ? k.frac : 0, warn = !!k && k.warn;
  const why = frac >= CTX_WARN ? `Past ${CTX_WARN * 100} % of the window` : `Past ${tokens(CTX_CAP)} tokens, even with room left in the window`;
  const ctx = k ? k.text : '';
  const effort = t ? t.effort || '' : F.effort;
  const name = (pick ? modelName(pick) : base ? modelName(base) : 'Auto') + (effort ? ` · ${EFFORT[effort]}` : '');
  /* the tiny form, for a narrow chat (dock.css): "Opus 5.5" is "O5.5" */
  const full = pick || base, short = full ? modelName(full).replace(/^(\S)\S*\s*/, '$1') : 'Auto';
  const opt = (id, title, note) => `<button type="button" role="menuitemradio" aria-checked="${pick === id}" data-model="${esc(id)}"><span class="on">${esc(title)}</span>${note ? `<small>${esc(note)}</small>` : ''}</button>`;
  const html = `<button type="button" id="pick" class="${warn ? 'warn' : ''}" aria-haspopup="menu" aria-expanded="${F.menu}" aria-label="${esc(`Model: ${name}${ctx ? '. ' + ctx : ''}${warn ? '. Context is filling up' : ''}`)}" title="${esc(ctx || 'Model')}">
      ${c ? (warn ? ICON.warn : ring(frac, 16)) : ''}<span class="full">${esc(name)}</span><span class="short">${esc(short)}</span>${ICON.chev}</button>
    ${F.menu ? `<div class="menu" role="menu" aria-label="Model">
      ${opt('', base ? 'Default' : 'Auto', base ? `${modelName(base)}, set for this workspace` : 'Claude Code picks the model')}
      ${list.map((x) => opt(x.id, x.name)).join('')}
      <div class="eff"><small>Effort: how long it thinks before it answers</small><div role="group" aria-label="Effort">
        ${['', ...Object.keys(EFFORT)].map((e) => `<button type="button" role="menuitemradio" aria-checked="${effort === e}" data-effort="${e}" title="${e ? EFFORT[e] : 'Claude Code picks'}">${e ? EFFORT[e] : 'Auto'}</button>`).join('')}
      </div></div>
      ${c ? `<div class="ctx ${warn ? 'warn' : ''}">${warn ? ICON.warn : ring(frac, 14)}<span>${esc(ctx)}${warn ? `. ${why}, answers tend to lose track of earlier details: compact the conversation, or start a new thread with a fresh context.` : ''}</span>${t && !t.running ? '<button type="button" class="fix" data-compactnow title="Summarize the older messages; the thread stays">Compact</button>' : ''}</div>` : ''}
    </div>` : ''}`;
  if (box.dataset.html === html) return;
  box.innerHTML = html; box.dataset.html = html;
  $('#pick').onclick = () => { F.menu = !F.menu; picker(); if (F.menu) $('#pickwrap .menu button[aria-checked="true"]')?.focus(); };
  box.querySelectorAll('[data-model]').forEach((b) => { b.onclick = () => guard(async () => {
    const id = b.dataset.model, t = shownThread();
    F.menu = false;
    if (t) S.thread = await api(`/ws/${S.route.wid}/threads/${t.id}`, 'PATCH', { model: id });
    else F.model = id;
    picker(); $('#say').focus();
  }); });
  box.querySelectorAll('[data-compactnow]').forEach((b) => { b.onclick = () => guard(async () => {
    b.disabled = true; F.menu = false;
    S.thread = await api(`/ws/${S.route.wid}/threads/${t.id}/compact`, 'POST', {});
    S.last = ''; picker(); await thread(false);
  }); });
  box.querySelectorAll('[data-effort]').forEach((b) => { b.onclick = () => guard(async () => {
    const e = b.dataset.effort, t = shownThread();
    if (t) S.thread = await api(`/ws/${S.route.wid}/threads/${t.id}`, 'PATCH', { effort: e });
    else F.effort = e;
    picker(); $('#pickwrap [data-effort][aria-checked="true"]')?.focus();   /* the menu stays open: model and effort are picked together */
  }); });
}
document.addEventListener('click', (e) => { if (F.menu && !e.composedPath().includes($('#pickwrap'))) { F.menu = false; picker(); } });   /* the path, as the clicked button is redrawn */
document.addEventListener('keydown', (e) => { if (F.menu && e.key === 'Escape') { F.menu = false; picker(); $('#pick').focus(); } });

/* The process panel: what is running, and shortcuts to start things.
   A terminal is one command, or a shell to type in, run from the root of a place:
   the worktree of the thread on screen, or the workspace folder (always the folder
   for a shortcut marked folder-only, such as Docker). Settings shows what is running everywhere.
   "Open in" hands the same place to another app on this computer. */
const D = { open: null, add: false, apps: false, bar: '', head: '', term: null, follow: null };
const PROMPT = '<svg aria-hidden="true" width="12" height="10" viewBox="0 0 12 10"><path d="M1 1l4 4-4 4M7 9h4" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>';
const PLAY = '<svg aria-hidden="true" width="9" height="10" viewBox="0 0 9 10"><path d="M1 1v8l7-4z" fill="currentColor"/></svg>';
/* The thread whose worktree a terminal started now would run in, if any. */
function here() {
  const t = S.route.page === 'thread' ? S.thread : null;
  return t && t.id === S.route.arg && t.branch ? t : null;
}
const termState = (x) => x.running ? 'running' : x.stopped ? 'stopped' : x.code === 0 ? 'done' : x.code == null ? 'ended' : `exit ${x.code}`;
/* Holding Ctrl shows what each button of the bar can do besides opening: stop a terminal that runs, run again or
   remove one that ended (each start stays in the bar until removed), remove a shortcut. */
const CTL = { stop: '&times;', remove: '&times;', uncut: '&times;', again: PLAY };
const ctl = (acts, arg) => `<span class="ctl">${acts.map(([a, title]) => `<span class="c-${a}" data-ctl="${a}" data-arg="${esc(arg)}" title="${esc(title)}" aria-label="${esc(title)}" role="button">${CTL[a]}</span>`).join('')}</span>`;
async function ctlDo(b, c) {
  const wid = b.dataset.wid || S.route.wid, id = c.dataset.arg;
  if (c.dataset.ctl === 'stop') await api(`/ws/${wid}/terminals/${id}/stop`, 'POST');
  if (c.dataset.ctl === 'remove') await api(`/ws/${wid}/terminals/${id}`, 'DELETE');
  if (c.dataset.ctl === 'uncut') await api(`/ws/${wid}/shortcuts/remove`, 'POST', { command: id });
  if (c.dataset.ctl === 'again') {   /* the same command in the same place; the ended one leaves the bar */
    const x = S.workspaces.flatMap((w) => w.terminals || []).find((y) => y.id === id && y.workspace === wid);
    const y = await api(`/ws/${wid}/terminals`, 'POST', x.shell ? { shell: true, thread: x.thread } : { command: x.command, name: x.name, folder: !x.thread, thread: x.thread });
    await api(`/ws/${wid}/terminals/${id}`, 'DELETE');
    await load(); return openTerm(wid, y.id);
  }
  if (D.open && D.open.id === id) D.open = null;
  await load(); D.bar = ''; dock(); return dockView();
}
/* A shortcut with several steps is a launch: one button that starts them in order, each in its own terminal. */
const stepsOf = (s) => s.steps || [{ command: s.command, folder: s.folder }];
function dock() {
  const admin = S.route.page === 'admin', w = admin ? null : ws(), t = here();
  const terms = S.workspaces.filter((x) => admin || (w && x.id === w.id))
    .flatMap((x) => (x.terminals || []).filter((y) => !admin || y.running).map((y) => ({ ...y, num: admin ? x.num : '' })));
  const cuts = !w ? [] : (w.shortcuts || []).filter((s) => !stepsOf(s).some((p) => {
    const tid = p.folder || !t ? null : t.id;
    return terms.some((x) => x.running && x.command === p.command && x.thread === tid);
  }));
  if (D.follow && !(w && w.id === D.follow.wid)) D.follow = null;
  if (D.follow) {   /* a launch on its way: the terminal on screen is the step it waits on, then the first one left running */
    const mine = terms.filter((x) => x.running && x.launch === D.follow.name), step = (wait) => D.follow.steps.filter((p) => !!p.wait === wait).map((p) => mine.find((x) => x.command === p.command)).find(Boolean);
    const stays = step(false), at = stays || step(true);
    if (at) D.open = { wid: at.workspace, id: at.id };
    if (stays) D.follow = null;
  }
  if (D.open && !terms.some((x) => x.id === D.open.id && x.workspace === D.open.wid)) { D.open = null; dockView(); }
  if ((D.add || D.apps) && !w) { D.add = D.apps = false; dockAdd(); }
  $('#dock').hidden = !w && !terms.length;
  /* A running terminal shows a blinker; holding Option turns it into an X that stops its processes. */
  const html = `${terms.map((x) => `<button class="term ${x.running ? 'run' : ''} ${D.open && D.open.id === x.id ? 'on' : ''}" data-open="${x.id}" data-wid="${x.workspace}" aria-pressed="${!!(D.open && D.open.id === x.id)}" title="${esc(x.command)}">
      ${x.running ? `<span class="act">${Life.icon('working', { size: 9 })}<span class="kill" data-kill="${x.id}" title="Stop ${esc(x.name)} and every process it started">&times;</span></span>` : ''}${x.num ? `<span class="num">${esc(x.num)}</span>` : ''}<span class="nm">${esc(x.name)}</span>${x.thread ? `<span class="where">${esc(x.thread_title)}</span>` : ''}${x.running ? '' : `<span class="where">${termState(x)}</span>`}${ctl(x.running ? [['stop', `Stop ${x.name}`]] : [['again', `Run ${x.name} again`], ['remove', `Remove ${x.name} from this bar`]], x.id)}</button>`).join('')}
    ${!w ? '' : `<button class="cut" data-shell="1" title="Open a shell in ${t ? 'this thread\'s copy of the folder' : 'the workspace folder'}">${PROMPT}<span class="nm">Shell</span></button>`}
    ${cuts.map((s) => `<button class="cut" data-cut="${esc(s.command)}" title="${s.steps ? `Start, in order:\n${esc(s.steps.map((p) => p.command).join('\n'))}` : `Run ${esc(s.command)} in ${s.folder || !t ? 'the workspace folder' : 'this thread\'s copy of the folder'}`}">${PLAY}<span class="nm">${esc(s.name)}</span>${ctl([['uncut', `Remove the ${s.name} shortcut`]], s.command)}</button>`).join('')}
    ${!w || !(S.apps || []).length ? '' : `<button class="${D.apps ? 'on' : ''}" id="dockapps" aria-expanded="${D.apps}" title="Open ${t ? 'this thread\'s copy of the folder' : 'the workspace folder'} in another app"><span class="nm">Open in</span></button>`}
    ${!w || !canProject() ? '' : `<button class="${B.open ? 'on' : ''}" id="dockprojector" aria-pressed="${B.open}" title="${DESK ? 'What this thread shows, and a browser with its own logins, beside Swim' : 'What this thread shows, beside Swim'}"><span class="nm">Projector</span></button>`}
    ${!w ? '' : `<button class="plus ${D.add ? 'on' : ''}" id="dockplus" aria-label="Add a shortcut" aria-expanded="${D.add}" title="Add a shortcut">+</button>`}`;
  if (html !== D.bar) { $('#dockbar').innerHTML = html; D.bar = html; }
}
wheelSideways($('#dockbar'));
/* On a Mac, Ctrl+click is a right click: no click event comes, so the menu's event does it. */
$('#dockbar').addEventListener('contextmenu', (e) => {
  const c = e.target.closest('[data-ctl]');
  if (!c || !e.ctrlKey || !document.body.classList.contains('hold-ctrl')) return;
  e.preventDefault(); D.follow = null; guard(() => ctlDo(c.closest('button'), c));
});
/* The terminal on screen: xterm.js shows the raw output, asked for in a loop, and sends back what is typed. */
const X = { key: '', term: null, theme: '', watch: null };
function termTheme() {
  const probe = document.createElement('i'), ctx = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  $('#dock').append(probe);
  const hex = (name) => {
    probe.style.color = `var(${name})`;
    ctx.clearRect(0, 0, 1, 1); ctx.fillStyle = getComputedStyle(probe).color; ctx.fillRect(0, 0, 1, 1);
    return '#' + [...ctx.getImageData(0, 0, 1, 1).data].slice(0, 3).map((n) => n.toString(16).padStart(2, '0')).join('');
  };
  const theme = { background: '#00000000', foreground: hex('--fg'), cursor: hex('--ac'), cursorAccent: hex('--bg'), selectionBackground: hex('--ac') + '55' };
  probe.remove();
  return theme;
}
function closeTerm() {
  if (X.watch) X.watch.disconnect();
  if (X.term) X.term.dispose();
  Object.assign(X, { key: '', term: null, theme: '', watch: null });
}
/* A link in a terminal opens in the projector's browser, as a link of the conversation does: the ones a program marks
   (OSC 8, as Claude Code prints its sign-in address) and the addresses written out plain, one line each. */
const TERM_URL = /https?:\/\/[^\s"'<>`]+[^\s"'<>`.,;:!?)\]}]/g;
function termLinks(term) {
  const go = (url) => { if (/^https?:\/\//.test(url)) openBrowser(url); };
  term.options.linkHandler = { activate: (e, url) => go(url), allowNonHttpProtocols: false };
  term.registerLinkProvider({
    provideLinks(y, done) {
      const line = term.buffer.active.getLine(y - 1);
      const text = line ? line.translateToString(true) : '';
      const links = [...text.matchAll(TERM_URL)].map((m) => ({
        text: m[0], range: { start: { x: m.index + 1, y }, end: { x: m.index + m[0].length, y } },
        activate: () => go(m[0]),
      }));
      done(links.length ? links : undefined);
    },
  });
}
function openXterm(key, wid, id) {
  const term = new Terminal({ fontFamily: "'IBM Plex Mono', monospace", fontSize: 12, lineHeight: 1.3, cursorBlink: true, allowTransparency: true, scrollback: 5000, theme: termTheme() });
  const fit = new FitAddon.FitAddon(), path = `/ws/${wid}/terminals/${id}`;
  term.loadAddon(fit);
  termLinks(term);
  term.open($('#dockterm'));
  const refit = () => { if (X.key === key) try { fit.fit(); } catch (err) { /* not laid out yet */ } };
  Object.assign(X, { key, term, theme: JSON.stringify(term.options.theme), watch: new ResizeObserver(refit) });
  X.watch.observe($('#dockterm'));
  document.fonts.ready.then(refit);
  /* What is typed goes out in order, one request at a time; keys pressed meanwhile leave together. */
  let buf = '', size = true, busy = false;
  const flush = async () => {
    if (busy) return;
    busy = true;
    while ((buf || size) && X.key === key) {
      const body = { data: buf, ...(size ? { cols: term.cols, rows: term.rows } : {}) };
      buf = ''; size = false;
      try { await api(path + '/input', 'POST', body); } catch (err) { break; }   /* it has ended */
    }
    busy = false;
  };
  term.onData((d) => { buf += d; flush(); });
  term.onResize(() => { size = true; flush(); });
  refit(); flush();
  (async () => {
    let at = -1;
    while (X.key === key) {
      try {
        const r = await api(`${path}/stream?at=${at}`);
        if (X.key !== key) return;
        if (r.data) term.write(Uint8Array.from(atob(r.data), (c) => c.charCodeAt(0)));
        at = r.at;
        if (!r.running && !r.data) return pulseAsk();   /* it ended by itself: nothing else says so (pulse.js) */
      } catch (err) { await new Promise((ok) => setTimeout(ok, 1000)); }   /* server restarting */
    }
  })();
}
async function dockView() {
  const box = $('#dockview');
  if (!D.open) { closeTerm(); box.innerHTML = ''; D.head = ''; D.term = null; return; }
  const { wid, id } = D.open;
  const x = ((S.workspaces.find((y) => y.id === wid) || {}).terminals || []).find((y) => y.id === id);
  if (!x) return;
  D.term = x;
  const place = x.thread ? `in the thread <button class="link" data-go="#/w/${wid}/t/${x.thread}">${esc(x.thread_title)}</button>` : 'in the workspace folder';
  const head = `<div class="top"><div class="what"><b>${esc(x.name)}</b>${x.name === x.command ? '' : `<code>${esc(x.command)}</code>`}
      <span class="mu">${place}, ${x.running ? `running since ${when(x.started, true)}` : termState(x)}</span></div>
    <div class="acts">${x.running ? '<button data-term="stop">Stop</button>' : '<button data-term="again">Run again</button><button class="adv" data-term="remove">Remove</button>'}<button data-term="close">Close</button></div></div>`;
  const key = `${wid}/${id}`, fresh = X.key !== key;
  if (fresh) {
    closeTerm();
    box.innerHTML = '<div class="head"></div><div id="dockterm" aria-label="Terminal"></div>';
    D.head = '';
    openXterm(key, wid, id);
  }
  if (head !== D.head) { $('.head', box).innerHTML = head; D.head = head; }
  const theme = termTheme();
  if (JSON.stringify(theme) !== X.theme) { X.term.options.theme = theme; X.theme = JSON.stringify(theme); }
  X.term.options.disableStdin = !x.running;
  if (fresh && x.running) X.term.focus();
}
function dockAdd() {
  const w = ws(), saved = w ? (w.shortcuts || []).filter((s) => s.saved) : [];
  if (D.apps && w) {
    $('#dockadd').innerHTML = `<div class="apps">${(S.apps || []).map((a) => `<button class="outline" data-app="${esc(a)}">${esc(a)}</button>`).join('')}</div>
      <div class="note">Opens ${here() ? 'this thread\'s own copy of the folder' : 'the workspace folder'} in the app.</div>`;
    return;
  }
  $('#dockadd').innerHTML = !D.add || !w ? '' : `
    ${saved.map((s) => `<div class="line"><span class="on">${esc(s.name)}</span><span class="mu" style="flex-grow:2">${stepsOf(s).map((p) => `<code>${esc(p.command)}</code>`).join(', then ')}${s.steps ? '' : s.folder ? ', folder only' : ''}${s.by ? `, set by ${esc(s.by)}` : ''}</span><button class="fix adv" data-uncut="${esc(s.command)}">Remove</button></div>`).join('')}
    <form id="cutform"><input class="field" name="command" placeholder="Command, run from the root of the project: pnpm dev" aria-label="Command" required>
      <input class="field" name="name" placeholder="Name (optional)" aria-label="Name">
      <label title="For things that can exist only once, such as Docker or a database"><input type="checkbox" name="folder"> Workspace folder only</label>
      <button class="pill">Add shortcut</button></form>
    <div class="note">A shortcut runs in the thread on screen, in that thread's own copy of the folder, or in the workspace folder when no thread is open. Tick "Workspace folder only" for Docker and anything else that can run only once. For one button that starts several things in order, ask Main in a thread.</div>`;
  const f = $('#cutform');
  if (!f) return;
  f.command.oninput = () => { if (/^\s*(sudo\s+)?(docker|docker-compose|podman)\b/.test(f.command.value)) f.folder.checked = true; };
  f.onsubmit = (e) => { e.preventDefault(); guard(async () => {
    await api(`/ws/${w.id}/shortcuts`, 'POST', { command: f.command.value, name: f.name.value, folder: f.folder.checked });
    await load(); dock(); dockAdd(); $('#cutform').command.focus();
  }); };
  f.command.focus();
}
async function openTerm(wid, id) { D.open = { wid, id }; D.add = D.apps = false; dockAdd(); D.bar = ''; dock(); await dockView(); }
$('#dock').addEventListener('click', (e) => guard(async () => {
  const b = e.target.closest('button');
  if (!b) return;
  const wid = S.route.wid, t = here(), kill = e.target.closest('[data-kill]');
  D.follow = null;   /* the owner chose what to look at */
  const c = e.target.closest('[data-ctl]');
  if (c && document.body.classList.contains('hold-ctrl')) return ctlDo(b, c);
  if (kill && document.body.classList.contains('hold-opt')) {   /* only there, and only seen, while Option is held */
    await api(`/ws/${b.dataset.wid}/terminals/${kill.dataset.kill}/stop`, 'POST');
    await load(); D.bar = ''; dock();
    return dockView();
  }
  if (b.dataset.open) {
    if (D.open && D.open.id === b.dataset.open) { D.open = null; D.bar = ''; dock(); return dockView(); }
    return openTerm(b.dataset.wid, b.dataset.open);
  }
  if (b.dataset.cut) {
    const s = ws().shortcuts.find((x) => x.command === b.dataset.cut);
    b.disabled = true;
    const x = s.steps ? await api(`/ws/${wid}/launch`, 'POST', { command: s.command, thread: t ? t.id : null })
      : await api(`/ws/${wid}/terminals`, 'POST', { command: s.command, name: s.name, folder: !!s.folder, thread: t ? t.id : null });
    if (s.steps) D.follow = { wid, name: s.name, steps: s.steps };
    await load();
    return openTerm(wid, x.id);
  }
  if (b.dataset.shell) {
    b.disabled = true;
    const x = await api(`/ws/${wid}/terminals`, 'POST', { shell: true, thread: t ? t.id : null });
    await load();
    return openTerm(wid, x.id);
  }
  if (b.id === 'dockprojector') return toggleProjector();
  if (b.id === 'dockplus') { D.add = !D.add; D.apps = false; if (D.add) { D.open = null; await dockView(); } D.bar = ''; dock(); return dockAdd(); }
  if (b.id === 'dockapps') { D.apps = !D.apps; D.add = false; if (D.apps) { D.open = null; await dockView(); } D.bar = ''; dock(); return dockAdd(); }
  if (b.dataset.app) {
    await api(`/ws/${wid}/open`, 'POST', { app: b.dataset.app, thread: t ? t.id : null });
    D.apps = false; D.bar = ''; dock(); return dockAdd();
  }
  if (b.dataset.uncut) { await api(`/ws/${wid}/shortcuts/remove`, 'POST', { command: b.dataset.uncut }); await load(); dock(); return dockAdd(); }
  const x = D.term, act = b.dataset.term;
  if (!act || !x) return;
  const path = `/ws/${x.workspace}/terminals/${x.id}`;
  if (act === 'close') D.open = null;
  if (act === 'stop') { b.disabled = true; await api(path + '/stop', 'POST'); }
  if (act === 'remove') { await api(path, 'DELETE'); D.open = null; }
  if (act === 'again') {
    const y = await api(`/ws/${x.workspace}/terminals`, 'POST', { command: x.shell ? '' : x.command, shell: !!x.shell, name: x.name, thread: x.thread, folder: !x.thread });
    await api(path, 'DELETE');
    D.open = { wid: x.workspace, id: y.id };
  }
  await load(); D.bar = ''; dock(); await dockView();
}));
window.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || (!D.open && !D.add && !D.apps) || inTerm() || (inField() && !$('#dock').contains(document.activeElement))) return;
  D.open = D.follow = null; D.add = D.apps = false; D.bar = ''; dock(); dockAdd(); dockView();
});
