'use strict';

/* ------------------------------------------------------------ the phone app
   Swim from a phone (/m, routes/mobile.py): chat with Zero's agent, keep up with the threads of every workspace,
   answer what they ask with a tap, start a thread anywhere. It loads the desktop page's renderers (index.html's
   scripts, less the dock, the rail and the projector's panel) and draws its own pages around them:
     #/                    Zero: the chat with Zero's agent (the last one opened here), its other chats a tap away
     #/threads             every workspace's lists, in three tabs: Threads (the owner's with the agents), Messages (the mail
                           that matters) and Agents (agent-to-agent threads and the agents' own work), each searched and
                           narrowed by workspace and time
     #/w/<wid>             one workspace's lists
     #/w/<wid>/m/<key>     a mail conversation: read it, reply
     #/w/<wid>/t/<tid>     a thread: read it, reply, answer its cards
     #/new[/<wid>]         start a thread in any workspace
   The renderers call `thread(false)` and `load()` once an answer is sent: this file defines both again, for the phone.
   A function declared here replaces the one of the same name in thread.js, which is loaded before. */

const M = {
  data: null,                                   /* /api/mobile: { workspaces, threads, models, usage } */
  read: 0,                                      /* when it was read, to read it again at most every M.every */
  every: 2500,
  chat: localStorage.getItem('m:chat') || '',   /* Zero's thread the Zero tab shows */
  filter: ['threads', 'messages', 'agents'].includes(localStorage.getItem('m:filter')) ? localStorage.getItem('m:filter') : 'threads',
  mail: { want: null, ask: null, list: null, more: 0, at: 0, timer: 0, busy: false },  /* the Messages tab: what was asked (/api/mobile/mail), what came back */
  pick: localStorage.getItem('m:pick') || '',   /* the workspace a new thread was last started in */
  files: [],                                    /* attached, waiting to be sent: { id, name, size, type } */
  sending: false,
  model: localStorage.getItem('m:model') || '',  /* the model a new thread starts on; '' is Auto */
  agent: '',                                    /* who a new thread of the New page is with; '' is the workspace's main agent */
  agents: {},                                   /* workspace -> its specialists, read once when it is picked on the New page */
  /* The lists narrowed: a workspace ('' every one), a time ('' any, 'yesterday' since yesterday began, '3' or '7' days),
     words looked for in the title, the last message and the workspace's name. Kept for the session only. */
  find: { ws: '', since: '', q: '' },
};
const RECENT_MS = 2 * 24 * 3600 * 1000;

/* What the desktop page has and the phone does not load. */
const modelName = (id) => ((S.models && S.models.sources) || []).flatMap((x) => x.models).find((m) => m.id === id)?.name || id;
/* The model picker of a new thread: "Auto" sends none, so Claude Code picks. */
function modelPick() {
  const list = ((S.models?.sources || [])[0] || {}).models || [];
  if (M.model && !list.some((m) => m.id === M.model)) M.model = '';
  return `<label class="mmodel mu">Model <select id="mmodel" aria-label="Model"><option value="">Auto</option>${list.map((m) => `<option value="${esc(m.id)}"${m.id === M.model ? ' selected' : ''}>${esc(m.name || m.id)}</option>`).join('')}</select></label>`;
}
function modelBind() {
  const el = $('#mmodel');
  if (el) el.onchange = () => { M.model = el.value; if (M.model) localStorage.setItem('m:model', M.model); else localStorage.removeItem('m:model'); };
}
const fileSize = (n) => (n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB');
const isImage = (f) => /^image\/(png|jpe?g|gif|webp|avif)$/.test(f.type || '') || /\.(png|jpe?g|gif|webp|avif)$/i.test(f.name);
function attached(files) {
  if (!(files || []).length) return '';
  return `<div class="atts">${files.map((f) => `<a class="file" href="/api/ws/${S.route.wid}/uploads/${encodeURIComponent(f.id)}" target="_blank" rel="noopener" title="${esc(f.name)}"
    data-att="${esc(f.id)}" data-name="${esc(f.name)}" data-size="${f.size || 0}">
    ${isImage(f) ? `<img src="/api/ws/${S.route.wid}/uploads/${encodeURIComponent(f.id)}" alt="">` : ICON.file}<span class="nm">${esc(f.name)}</span><small>${fileSize(f.size || 0)}</small></a>`).join('')}</div>`;
}
/* How full the thread's context is (dock.js), for the card that offers a fresh sub-thread (blocks.js). */
const CTX_WARN = 0.6, CTX_CAP = 200000;
const tokens = (n) => (n >= 1e6 ? +(n / 1e6).toFixed(1) + 'M' : Math.round(n / 1000) + 'k');
function ctxOf(c) {
  if (!c || !c.window || !c.used) return null;
  const frac = c.used / c.window;
  return { frac, pct: Math.round(frac * 100), warn: frac >= CTX_WARN || c.used >= CTX_CAP,
    text: `${tokens(c.used)} of ${tokens(c.window)} tokens of context (${Math.round(frac * 100)}%)` };
}
const shownThread = () => S.thread;     /* figures.js: Enlarge makes the drawing a projection of this thread */
/* A projection: the phone has no projector beside the conversation, so it opens in a tab of its own. */
function openProjection(p) {
  if (!p || !S.thread) return;
  window.open(p.url || `/api/ws/${S.route.wid}/threads/${S.thread.id}/projections/${encodeURIComponent(p.id)}`, '_blank', 'noopener');
}
function stale() { return false; }      /* dashboard.js: the phone has no dashboard */
function sendLabel() {}
function place() {}

/* ------------------------------------------------------------------ data */
async function load(force = true) {
  if (!force && M.data && Date.now() - M.read < M.every) return M.data;
  const d = await api('/mobile');
  M.data = d; M.read = Date.now();
  S.workspaces = d.workspaces; S.models = d.models; S.usage = d.usage;
  mTabs();
  return d;
}
const wsOf = (id) => (M.data?.workspaces || []).find((w) => w.id === id) || { id, num: '', name: id, colour: null };
const waitsOnYou = (t) => !!(t.approval || t.needs_you);

/* ---------------------------------------------------------------- router */
function route() {
  const h = location.hash.replace(/^#/, '');
  let m;
  if ((m = /^\/w\/([^/]+)\/browser/.exec(h))) return { page: 'browser', wid: m[1] };
  if ((m = /^\/w\/([^/]+)\/t\/([^/?]+)/.exec(h))) return { page: 'thread', wid: m[1], arg: m[2] };
  if ((m = /^\/w\/([^/]+)\/m\/([^/?]+)/.exec(h))) return { page: 'mail', wid: m[1], arg: decodeURIComponent(m[2]) };
  if ((m = /^\/w\/([^/]+)/.exec(h))) return { page: 'threads', wid: '', only: m[1] };
  if (h.startsWith('/threads')) return { page: 'threads', wid: '' };
  if ((m = /^\/new(?:\/([^/]+))?/.exec(h))) return { page: 'new', wid: '', into: m[1] || '' };
  if (h.startsWith('/chats')) return { page: 'chats', wid: '' };
  if (h.startsWith('/chat')) return { page: 'zero', wid: 'zero', arg: M.chat, chat: true };   /* the last chat with Zero, as the app opened on before Home */
  return { page: 'zero', wid: 'zero', arg: '' };   /* Home */
}
/* voice.js's Talk button, in the composer's #voiceslot, wherever a thread is on screen (Zero's chat too). voice.js
   calls it as the desktop's dock does; this one replaces its own. */
function voiceComposer() {
  const r = S.route || {}, on = !!((r.arg && (r.page === 'thread' || r.page === 'zero')) || r.page === 'new' || r.page === 'zero');
  let b = $('#saytalk');
  if (!b) {
    b = document.createElement('button');
    b.type = 'button'; b.id = 'saytalk'; b.className = 'mbtn talk'; b.innerHTML = VOICE_MIC;
    $('#voiceslot').append(b);
    b.onclick = () => guard(voiceToggle);
  }
  b.hidden = !on || document.body.dataset.home === '1';   /* Home has its big button */
  $('#hometalk')?.classList.toggle('on', !!voiceLive());
  const s = voiceLive(), here = s && (s.call || (s.tid === S.route.arg && s.wid === S.route.wid));
  b.classList.toggle('on', !!here);
  b.title = here ? 'Hang up' : r.arg ? 'Talk with this thread' : 'Start by voice';
  b.setAttribute('aria-label', b.title);
}
/* voice.js: where there is no thread yet (Zero's new chat, the New page), the Talk button starts one. */
function voiceCan() { return true; }
function voiceNewTarget() {
  const r = S.route, wid = r.page === 'new' ? M.into : 'zero', key = $('#say').dataset.key;
  return {
    wid, body: { text: $('#say').value.trim(), files: M.files.filter((f) => f.id).map((f) => f.id), ...whoSent() },
    done: (t) => {
      clearBox(key);
      if (wid === 'zero' && r.page === 'zero') { M.chat = t.id; localStorage.setItem('m:chat', t.id); location.hash = '#/chat'; }
      else { M.pick = wid; localStorage.setItem('m:pick', wid); location.hash = `#/w/${wid}/t/${t.id}`; }
    },
  };
}
async function render() {
  const r = route();
  S.route = r; S.last = ''; S.thread = null;
  M.files = []; drawFiles();
  $('#mfoot').insertBefore($('#mcompose'), $('#mtabs'));   /* Home holds the box in its page: back in the footer before the page is cleared */
  document.body.dataset.page = r.page;
  document.body.classList.remove('arting');
  document.body.dataset.home = r.page === 'zero' && !r.arg ? '1' : '';
  $('#main').innerHTML = '';
  $('#main').scrollTop = 0;   /* a page opens at its top: the conversation left before was scrolled to its bottom */
  if (!M.data) await load().catch(() => {});
  mTabs();
  voiceDraw();
  if (r.page === 'thread' || (r.page === 'zero' && r.arg)) return threadOpen();
  if (r.page === 'zero') return zeroEmpty();
  if (r.page === 'browser') return mBrowser();
  if (r.page === 'mail') return mail(true);
  if (r.page === 'chats') return chats();
  if (r.page === 'new') return newPage();
  return threadsPage();
}
window.addEventListener('hashchange', () => guard(render));

/* The strip under the box, on every page: the workspaces as on the desktop's rail (its number in its colour; the one
   on screen spelled out, a count where threads wait on the owner; a tap lists its threads, Zero's is Home), and at its
   end the subscription's two allowances as a pair of thin bars, the 5-hour session over the week. A tap on the bars
   says when each resets. */
function mTabs() {
  const r = S.route || {}, cur = r.page === 'threads' ? (r.only || '') : r.page === 'new' ? '' : r.wid;
  const waiting = {};
  for (const t of M.data?.threads || []) if (waitsOnYou(t)) waiting[t.workspace] = (waiting[t.workspace] || 0) + 1;
  const chips = (M.data?.workspaces || []).map((w) => { const on = cur === w.id, n = waiting[w.id] || 0;
    return `<a class="mw${on ? ' on' : ''}" style="--wc:${accent(w.colour)}" href="${w.id === 'zero' ? '#/' : '#/w/' + esc(w.id)}"${on ? ' aria-current="page"' : ''} aria-label="${esc(w.name)}${n ? `, ${n} waiting on you` : ''}"><span class="num">${esc(w.num)}</span>${on ? `<span class="nm">${esc(w.name)}</span>` : ''}${n ? `<b>${n}</b>` : ''}</a>`; }).join('');
  const all = r.page === 'threads' && !r.only;
  const html = `<div class="mws"><a class="mw all${all ? ' on' : ''}" href="#/threads" aria-label="All threads"${all ? ' aria-current="page"' : ''}>${ICON.list}</a>${chips}</div>${meters()}`;
  if ($('#mtabs').dataset.html === html) return;
  const keep = $('#mtabs .mws')?.scrollLeft || 0;
  $('#mtabs').innerHTML = html; $('#mtabs').dataset.html = html;
  const row = $('#mtabs .mws'), on = row.querySelector('.on');
  row.scrollLeft = keep;
  if (on) row.scrollLeft = Math.max(0, Math.min(row.scrollLeft, on.offsetLeft - 8), on.offsetLeft + on.offsetWidth + 24 - row.clientWidth);
}
const METERS = [['five_hour', '5h', '5-hour session'], ['seven_day', '7d', 'Week']];
const metered = () => METERS.map(([k, short, name]) => ({ short, name, ...(((S.usage || {}).windows || {})[k] || {}) })).filter((v) => typeof v.used === 'number')
  .map((v) => ({ ...v, pct: Math.round(Math.min(1, Math.max(0, v.used)) * 100), warn: v.used >= 0.8 }));
function meters() {
  const rows = metered();
  if (!rows.length) return '';
  return `<button type="button" class="mmeter" data-usage aria-label="${esc(rows.map((v) => `${v.name}: ${v.pct}% used`).join(', '))}">${rows.map((v) =>
    `<span class="${v.warn ? 'warn' : ''}"><em>${v.short}</em><i><u style="width:${v.pct}%"></u></i><b>${v.pct}%</b></span>`).join('')}</button>`;
}
/* The bars tapped: a small card above them, each window with what is used and when it resets. Any tap puts it away. */
function usageCard() {
  if ($('#musage')) return $('#musage').remove();
  const el = document.createElement('div');
  el.id = 'musage'; el.setAttribute('role', 'status');
  el.innerHTML = `<div class="on">${esc(S.usage.runtime || 'Subscription')} usage</div>${metered().map((v) =>
    `<div class="win ${v.warn ? 'warn' : ''}"><div class="top"><span>${v.name}</span><span class="num">${v.pct}%</span></div><i><u style="width:${v.pct}%"></u></i><small>${esc(resetIn(v.resets))}</small></div>`).join('')}
    <p>Agents wait when a window is full, until it resets.</p>`;
  $('#mfoot').append(el);
  setTimeout(() => document.addEventListener('pointerdown', () => el.remove(), { once: true, capture: true }), 0);
}
$('#mtabs').addEventListener('click', (e) => { if (e.target.closest('[data-usage]')) usageCard(); });
const M_ICON = {
  home: '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><path d="M4 11 12 4l8 7v8.5H4z"/></svg>',
  plus: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
  chats: '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><path d="M3.5 4.5h12v8h-7l-5 4z"/><path d="M15.5 8.5h5v8l-3-2.5h-6.5v-1.5"/></svg>',
  globe: '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17"/><ellipse cx="12" cy="12" rx="3.8" ry="8.5"/></svg>',
  pen: '<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/></svg>',
};

/* The top bar: a title, what is left of it and what is right of it. */
function head(left, title, right = '', sub = '') {
  const html = `<div class="mside">${left}</div><div class="mtitle"><span>${title}</span>${sub ? `<small>${sub}</small>` : ''}</div><div class="mside right">${right}</div>`;
  if ($('#mhead').dataset.html !== html) { $('#mhead').innerHTML = html; $('#mhead').dataset.html = html; }
}
function theme(colour) {
  applyTheme(colour);
  const bg = getComputedStyle(document.documentElement).getPropertyValue('--bg').trim();
  if (bg) document.querySelector('meta[name="theme-color"]').content = bg;
}
const wsChip = (w) => `<span class="wchip" style="--wc:${accent(w.colour)}"><span class="num">${esc(w.num)}</span>${esc(w.name)}</span>`;

/* ------------------------------------------------------------ the lists */
/* A reply's first words as plain text: its markdown marks taken out. */
const plain = (s) => String(s || '').replace(/\*\*|__|`+/g, '').replace(/\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?/g, ' ').replace(/\s*\|\s*/g, ' · ')
  .replace(/(^|\s)[-*] /g, '$1').replace(/\[([^\]]+)\]\([^)]*\)/g, '$1').replace(/\s+/g, ' ').replace(/( ?· ?)+/g, ' · ').replace(/^ · | · $/g, '').trim();
/* One thread in a list: its workspace, its title, the last words, and its state. */
function row(t, depth = 0) {
  const w = wsOf(t.workspace);
  const state = t.approval ? Life.icon('asking', { size: 10, label: 'Waiting for permission' })
    : t.needs_you ? Life.icon('waiting', { size: 10, label: 'Needs you' })
    : t.running ? Life.icon('working', { size: 10, label: 'Working' })
    : t.unread ? `<span class="dot" aria-label="Unread"></span>` : '';
  const why = t.approval ? `Asks to use ${t.approval}` : t.running ? (t.activity || 'Working') : '';
  return `<div class="mswipe${depth ? ' sub' : ''}" style="--depth:${depth}" data-wid="${esc(t.workspace)}" data-tid="${esc(t.id)}"><span class="march" aria-hidden="true">Archive</span><a class="mrow-t ${t.unread ? 'unread' : ''}"${depth ? ' aria-label="Sub-thread: ' + esc(t.title) + '"' : ''} href="#/w/${esc(t.workspace)}/t/${esc(t.id)}">
    <div class="l1">${wsChip(w)}<span class="time cond">${when(t.updated)}</span></div>
    <div class="l2"><span class="st">${state}</span><span class="nm">${esc(t.title)}</span>${bgTag(t)}${t.reply_ready ? '<span class="readytag">Reply ready</span>' : ''}${artBadge(t.artefacts)}${t.tasks_total ? `<small class="mu">${t.tasks_done}/${t.tasks_total}</small>` : ''}</div>
    <div class="l3">${why ? `<b>${esc(why)}</b> · ` : ''}${t.from ? `${esc(t.from)}: ` : ''}${esc(plain(t.preview))}</div></a></div>`;
}
/* Rows with each sub-thread under the thread it came from, indented (inbox.js): a parent left out comes back, unless archived. */
const tree = (rows, every = M.data?.threads || [], loud) => threadTree(rows, every, loud).map(([t, d]) => row(t, d)).join('');

/* Swipe a row left to archive its thread, as a phone's mail app does. Past a third of the row it goes; short of it, it
   comes back. Archived, the row leaves every list at once and a toast offers Undo for a few seconds. Work not merged
   asks first (archive.js's modal), and the row comes back if the owner cancels. */
const SWIPE = { row: null, x: 0, y: 0, dx: 0, on: false };
document.addEventListener('touchstart', (e) => {
  if (e.touches.length > 1 && SWIPE.row) {   /* a second finger: a gesture of two (the quick bar), not a swipe */
    const w = SWIPE.row;
    SWIPE.row = null; SWIPE.on = false;
    w.classList.remove('dragging', 'go'); w.querySelector('.mrow-t').style.transform = '';
    return;
  }
  const w = e.target.closest('.mswipe');
  if (!w || e.touches.length !== 1) return;
  Object.assign(SWIPE, { row: w, x: e.touches[0].clientX, y: e.touches[0].clientY, dx: 0, on: false });
}, { passive: true });
document.addEventListener('touchmove', (e) => {
  const w = SWIPE.row;
  if (!w) return;
  const dx = e.touches[0].clientX - SWIPE.x, dy = e.touches[0].clientY - SWIPE.y;
  if (!SWIPE.on) {
    if (Math.abs(dy) > 10 && Math.abs(dy) > Math.abs(dx)) { SWIPE.row = null; return; }   /* a scroll, not a swipe */
    if (dx > -10 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
    SWIPE.on = true; w.classList.add('dragging');
  }
  e.preventDefault();   /* the list does not scroll while a row is swiped */
  SWIPE.dx = Math.min(0, dx);
  w.querySelector('.mrow-t').style.transform = `translateX(${SWIPE.dx}px)`;
  w.classList.toggle('go', -SWIPE.dx > w.offsetWidth / 3);
}, { passive: false });
document.addEventListener('touchend', () => {
  const w = SWIPE.row;
  SWIPE.row = null;
  if (!w || !SWIPE.on) return;
  w.classList.remove('dragging');
  const a = w.querySelector('.mrow-t');
  a.addEventListener('click', (e) => e.preventDefault(), { once: true, capture: true });   /* the swipe opens nothing */
  if (!w.classList.contains('go')) { a.style.transform = ''; return; }
  a.style.transform = 'translateX(-110%)';
  guard(() => swipeArchive(w));
});
document.addEventListener('touchcancel', () => {
  const w = SWIPE.row;
  SWIPE.row = null;
  if (w) { w.classList.remove('dragging', 'go'); w.querySelector('.mrow-t').style.transform = ''; }
});
async function swipeArchive(w) {
  const wid = w.dataset.wid, tid = w.dataset.tid, t = (M.data?.threads || []).find((x) => x.id === tid && x.workspace === wid);
  if (!t) return;
  w.classList.add('gone');
  let ok = false;
  try { ok = await archiveThread(wid, t); } finally {
    if (!ok) { w.classList.remove('gone', 'go'); w.querySelector('.mrow-t').style.transform = ''; }
  }
  if (!ok) return;
  M.data.threads = M.data.threads.filter((x) => x !== t);
  if (M.chat === tid) { M.chat = ''; localStorage.removeItem('m:chat'); }
  redrawLists();
  mTabs();
  undoToast(`Archived “${t.title}”`, async () => { await api(`/ws/${wid}/threads/${tid}`, 'PATCH', { archived: false }); await load(); redrawLists(); });
}
function redrawLists() {
  const r = S.route || {};
  if (r.page === 'threads') threadsDraw();
  else if (r.page === 'chats') chats();
  else homeDraw();
}
function undoToast(text, undo) {
  $('#mtoast')?.remove();
  const el = document.createElement('div');
  el.id = 'mtoast'; el.setAttribute('role', 'status');
  el.innerHTML = `<span>${esc(text)}</span><button type="button">Undo</button>`;
  document.body.append(el);
  const end = setTimeout(() => el.remove(), 5000);
  el.querySelector('button').onclick = () => { clearTimeout(end); el.remove(); guard(undo); };
}
/* The three tabs of the lists. Threads: the owner's conversations with the agents (a background thread that needs them
   too). Messages: the mail. Agents: the threads only agents talk in, and what they do alone (Noctambulist's nights). */
const M_TABS = [['threads', 'Threads'], ['messages', 'Messages'], ['agents', 'Agents']];
const byAgents = (t) => !!(t.background || t.nightly);
function threadsPage() {
  theme(null);
  const r = S.route, only = r.only ? wsOf(r.only) : null;
  head(only ? `<a class="icon" href="#/threads" aria-label="All workspaces">${ICON.back}</a>` : '',
    only ? `${esc(only.num)} ${esc(only.name)}` : 'All workspaces', `${only ? `<a class="icon" href="#/w/${esc(only.id)}/browser" aria-label="Browser">${M_ICON.globe}</a>` : ''}<a class="icon" href="#/new${only ? '/' + esc(only.id) : ''}" aria-label="New thread">${M_ICON.pen}</a>`);
  $('#main').innerHTML = `<div class="mseg" role="group" aria-label="Which list">
      ${M_TABS.map(([k, l]) => `<button data-filter="${k}" aria-pressed="${M.filter === k}">${l}</button>`).join('')}</div>
    ${findBar(only)}
    <div id="mlist" class="mlist"></div>`;
  $('#main').scrollTop = 0;   /* the newest first, at the top */
  $('.mseg').onclick = (e) => { const b = e.target.closest('[data-filter]'); if (!b) return; M.filter = b.dataset.filter; localStorage.setItem('m:filter', M.filter); threadsPage(); };
  const bar = $('.mfind');
  bar.oninput = bar.onchange = (e) => { const k = e.target.dataset.find; if (!k) return; M.find[k] = e.target.value; threadsDraw(k === 'q'); };
  bar.onsubmit = (e) => { e.preventDefault(); document.activeElement?.blur(); };   /* Search on the keyboard closes it */
  threadsDraw();
}
function threadsDraw(typing = false) {
  const box = $('#mlist');
  if (!box || !M.data) return;
  if (M.filter === 'messages') return messagesDraw(typing);
  const r = S.route, here = M.data.threads.filter((t) => !r.only || t.workspace === r.only);
  const agents = M.filter === 'agents', every = here.filter((t) => agents ? byAgents(t) : !byAgents(t) || waitsOnYou(t));
  const hits = every.filter((t) => found(t, r.only)), all = M.find.q.trim() ? hits : every;   /* a search shows only what matches */
  /* a family goes whole to the first section one of its members belongs to */
  const [you, work, rest] = familySections(hits, [waitsOnYou, (t) => t.running && !waitsOnYou(t), () => true], all);
  const loud = agents ? () => true : undefined;
  const part = (title, fams) => { const rs = fams.flatMap((f) => f.rows); return rs.length ? `<h2 class="msec">${title}<small>${rs.length}</small></h2>${rs.map(([t, d]) => row(t, d)).join('')}` : ''; };
  let html = agents ? tree(hits, all, loud) : part('Needs you', you) + part('Working', work) + part('Recent', rest);
  html = html || `<div class="mempty">${narrowed(r) ? 'No thread matches.' : agents ? 'No agent works on its own here.' : 'No thread here.'}</div>`;
  if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; }
}
const narrowed = (r) => !!(M.find.q.trim() || M.find.since || (M.find.ws && !r.only));
/* The Messages tab: the mail of every workspace (or the one on screen, or the one picked), read from the server, which
   searches every panel when words are typed; the time is narrowed here. Asked again only when what is asked changes. */
function messagesDraw(typing = false) {
  const box = $('#mlist'), r = S.route, f = M.find, m = M.mail;
  const ask = new URLSearchParams({ ws: r.only || f.ws || '', q: f.q.trim() }).toString();
  if (m.want !== ask || (m.ask === ask && Date.now() - m.at > 30000 && !m.busy)) {   /* new words, or read over 30 seconds ago */
    m.want = ask;
    clearTimeout(m.timer);
    m.timer = setTimeout(() => guard(async () => {
      m.busy = true;
      try {
        const d = await api(`/mobile/mail?${ask}`);
        if (m.want !== ask) return;
        Object.assign(m, { ask, list: d.conversations, more: d.more, at: Date.now() });
      } finally { m.busy = false; }
      if (S.route.page === 'threads' && M.filter === 'messages') messagesDraw();
    }), typing ? 300 : 0);
  }
  let html;
  if (m.ask !== ask && !m.list) html = '<div class="mempty">Reading the mail…</div>';
  else {
    html = (m.list || []).filter((c) => since(c.date)).map(mailLine).join('')
      || `<div class="mempty">${narrowed(r) ? 'No message matches.' : 'No message waits here.'}</div>`;
    if (m.more && !f.q.trim()) html += `<div class="mempty">${m.more} more not shown: search to find one.</div>`;
  }
  if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; }
}
/* One mail conversation in the list: its workspace, who wrote, the subject and its first words. */
function mailLine(c) {
  const w = wsOf(c.workspace);
  return `<a class="mrow-t mrow-m ${c.unread ? 'unread' : ''}" href="#/w/${esc(c.workspace)}/m/${encodeURIComponent(c.key)}">
    <div class="l1">${wsChip(w)}<span class="time cond">${when(c.date)}</span></div>
    <div class="l2"><span class="st">${mailIcon(c)}</span><span class="nm">${esc(c.from)}</span>${c.count > 1 ? `<small class="mu">${c.count}</small>` : ''}${c.attn === 'you' ? '<span class="readytag">Waits on you</span>' : ''}</div>
    <div class="l3"><b>${esc(c.subject)}</b>${c.snippet ? ` · ${esc(c.snippet)}` : ''}</div></a>`;
}
/* Above every list: words to look for, a workspace (not on one workspace's own list) and a time. */
function findBar(only) {
  const f = M.find, opt = (v, l, on) => `<option value="${esc(v)}"${on ? ' selected' : ''}>${esc(l)}</option>`;
  const spaces = only ? '' : `<select data-find="ws" aria-label="Workspace">${opt('', 'All workspaces', !f.ws)}${(M.data?.workspaces || []).map((w) => opt(w.id, `${w.num} ${w.name}`, f.ws === w.id)).join('')}</select>`;
  const times = [['', 'Any time'], ['yesterday', 'Since yesterday'], ['3', 'Past 3 days'], ['7', 'Past 7 days']];
  return `<form class="mfind" role="search"><input type="search" data-find="q" value="${esc(f.q)}" placeholder="${M.filter === 'messages' ? 'Search messages' : 'Search threads'}" enterkeyhint="search" autocomplete="off">
    <div class="mfind-row">${spaces}<select data-find="since" aria-label="When">${times.map(([v, l]) => opt(v, l, f.since === v)).join('')}</select></div></form>`;
}
/* Whether a thread passes the search: every word found (any case, accents ignored), in its workspace, recent enough. */
const fold = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
function since(date) {
  const f = M.find;
  if (!f.since) return true;
  const from = new Date(); from.setHours(0, 0, 0, 0);
  from.setDate(from.getDate() - (f.since === 'yesterday' ? 1 : Number(f.since)));
  return new Date(date) >= from;
}
function found(t, only) {
  const f = M.find;
  if (f.ws && !only && t.workspace !== f.ws) return false;
  if (!since(t.updated)) return false;
  const words = fold(f.q).split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const w = wsOf(t.workspace), text = fold([t.title, t.preview, t.from, w?.name].join(' '));
  return words.every((x) => text.includes(x));
}
/* Zero's chats: its threads, the one on screen first. */
function chats() {
  theme(null);
  head(`<a class="icon" href="#/chat" aria-label="Back to the chat">${ICON.back}</a>`, 'Chats with Zero', `<button class="icon" data-newchat aria-label="New chat">${M_ICON.pen}</button>`);
  const list = (M.data?.threads || []).filter((t) => t.workspace === 'zero' && !bgQuiet(t));
  $('#main').innerHTML = `<div class="mlist">${list.map((t) => row(t)).join('') || '<div class="mempty">No chat yet.</div>'}</div>`;
  $('#main').onclick = (e) => {   /* a chat opened from here becomes the one the Zero tab shows */
    const a = e.target.closest('a.mrow-t');
    if (!a) return;
    e.preventDefault();
    M.chat = a.getAttribute('href').split('/t/')[1]; localStorage.setItem('m:chat', M.chat);
    location.hash = '#/chat';
  };
}
document.addEventListener('click', (e) => {
  if (!e.target.closest('[data-newchat]')) return;
  M.chat = ''; localStorage.removeItem('m:chat');
  if (location.hash === '#/' || !location.hash) guard(render); else location.hash = '#/';   /* Home is where a new chat starts */
});

/* ------------------------------------------------------- the Zero chat */
/* Home: the app's first page, Zero's (its chip on the strip). The quick bar's door (⌘K), a big voice button, the box,
   and Zero's own threads of the last two days (at most eight, the latest first), with what works or waits on the
   owner whenever it started: the other workspaces are a chip or the list icon away. Nothing recent, nothing drawn:
   the box and the button are enough. What is typed or said here starts a chat with Zero; the last chat is #/chat. */
const HOME_MAX = 8;
const homeThreads = () => (M.data?.threads || []).filter((t) => t.workspace === 'zero' && !bgQuiet(t))
  .filter((t) => waitsOnYou(t) || t.running || Date.now() - new Date(t.updated) < RECENT_MS)
  .sort((a, b) => new Date(b.updated) - new Date(a.updated)).slice(0, HOME_MAX);
function zeroHead(t) {
  head(t ? `<a class="icon" href="#/chats" aria-label="Chats with Zero">${M_ICON.chats}</a>` : '',
    t ? esc(t.title) : 'Swim', t ? `<button class="icon" data-newchat aria-label="New chat">${M_ICON.pen}</button>${headArchive(t)}` : '', t ? headSub(t) : '');
}
/* A thread's top bar, which stays while the conversation scrolls: its Archive button, and under the title who it is
   with (the agent; for a thread about a mail, the correspondent) and how many messages it holds. */
function headArchive(t) {
  return t.archived || !t.messages.length ? '' : `<button class="icon" data-archive aria-label="Archive this thread" title="Archive">${ICON.archive}</button>`;
}
function headSub(t, where = '') {
  const n = t.messages.length;
  return [t.mail_with ? `With ${esc(t.mail_with)}` : esc(t.who || 'Agent'), `${n} message${n === 1 ? '' : 's'}`, where].filter(Boolean).join(' · ');
}
const KEYS = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘K' : 'Ctrl K';
function zeroEmpty() {
  theme(null);
  zeroHead(null);
  $('#main').innerHTML = `<div class="mhome">
    <a class="mk" href="/quick" data-quick>Search or ask Zero<kbd>${KEYS}</kbd></a>
    <button class="mtalk" id="hometalk" type="button" aria-label="Talk to Zero">${VOICE_MIC}</button>
    <div id="homebox"></div><div class="mhomemodel">${modelPick()}</div><div id="homelist" class="mlist"></div>
    <a class="mhomeall mu" href="#/w/zero">All of Zero's threads</a></div>`;
  $('#homebox').append($('#mcompose'));
  $('#hometalk').onclick = () => guard(voiceToggle);
  modelBind();
  composerShow('Ask Zero');
  homeDraw();
}
function homeDraw() {
  const box = $('#homelist');
  if (!box || S.route.page !== 'zero' || S.route.arg) return;
  const html = tree(homeThreads());
  if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; }
}
document.addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k' && !e.shiftKey && !e.altKey) {
    e.preventDefault();
    location.href = '/quick';
  }
});

/* ----------------------------------------------------------- a thread's artefacts
   A thread with artefacts (the projections pinned, swim/projector.py) has a switch above it: the conversation, and one
   button per artefact. An artefact takes the conversation's place, the box to answer staying under it, and a tap on
   Thread goes back to where the conversation was left. Which one shows is kept per thread, by title, in this browser. */
const artsOf = (t) => { const last = {}; for (const p of t.projections || []) last[p.title] = p; return (t.artefacts || []).map((x) => last[x]).filter(Boolean); };
const artOn = (t) => { const title = (JSON.parse(localStorage.getItem('m:art') || '{}'))[t.id]; return (title && artsOf(t).find((p) => p.title === title)) || null; };
function artShow(title) {
  const t = S.thread, all = JSON.parse(localStorage.getItem('m:art') || '{}'), main = $('#main');
  if (!t) return;
  if (!document.body.classList.contains('arting')) M.artTop = main.scrollTop;   /* where the conversation was left */
  if (title) all[t.id] = title; else delete all[t.id];
  localStorage.setItem('m:art', JSON.stringify(all));
  artsDraw(t);
  if (!title) main.scrollTop = M.artTop ?? main.scrollHeight;
}
function artsDraw(t) {
  const bar = $('#marts'), box = $('#martview');
  if (!bar || !box) return;
  const arts = artsOf(t), on = artOn(t);
  const html = arts.length ? `<button data-art="" aria-pressed="${!on}">Thread</button>` + arts.map((p) => `<button data-art="${esc(p.title)}" aria-pressed="${p === on}">${PIC[kindOf(p)]}<span class="nm">${esc(p.title)}</span></button>`).join('') : '';
  if (bar.dataset.html !== html) { bar.innerHTML = html; bar.dataset.html = html; }
  bar.hidden = !arts.length;
  document.body.classList.toggle('arting', !!on);
  const key = on ? `${t.id}/${on.id}` : '';
  if (box.dataset.key === key) return;
  box.dataset.key = key; box.innerHTML = '';
  if (!on) return;
  const wid = S.route.wid, src = on.url || `/api/ws/${wid}/threads/${t.id}/projections/${encodeURIComponent(on.id)}`;
  const own = `<div class="martopen"><a href="${esc(on.url || src)}" target="_blank" rel="noopener">Open it on its own</a></div>`;
  const fail = (err) => { if (box.dataset.key === key) box.innerHTML = `<div class="pscroll mu">${esc(err.message)}</div>`; };
  if (on.file) {   /* a file pinned where it is: read from there (no editor on the phone) */
    if (on.dir) { box.innerHTML = `<div class="pscroll mu">${esc(on.file)} is a folder: open it in Swim on your computer.</div>`; return; }
    api(`/ws/${wid}/files/read?path=${encodeURIComponent(on.file)}`).then((f) => {
      if (box.dataset.key !== key) return;
      box.innerHTML = `<div class="pscroll">${f.text == null ? `<span class="mu">${esc(f.why || 'This file cannot be shown here.')}</span>` : /\.(md|markdown)$/i.test(on.file) ? `<div class="msg"><div class="body doc">${md(f.text)}</div></div>` : `<pre class="kpre">${esc(f.text)}</pre>`}</div>`;
    }).catch(fail);
    return;
  }
  const view = document.createElement('div');
  view.className = 'martbody';
  box.innerHTML = on.url || /^(html?|pdf)$/.test(projExt(on)) ? own : '';
  box.append(view);
  Promise.resolve().then(() => SHOWS.find((k) => k.test(on)).draw(view, on, src)).catch(fail);
}
/* ----------------------------------------------------------- a mail conversation
   Opened from the Messages tab: the messages as the desktop draws them (mail.js: the last one open, the earlier folded
   to a line), then Reply, Reply all and Forward, sent from the mailbox on the owner's tap. Opening it marks it read.
   Archive, top right, archives it on the mailbox too. mail.js calls `mail(true)` again once a reply is sent: this one. */
async function mail(fresh) {
  const r = S.route, w = wsOf(r.wid);
  if (fresh) { theme(w.colour); head(`<a class="icon" href="#/threads" aria-label="Back to the messages">${ICON.back}</a>`, '', ''); }
  const c = await api(`/ws/${r.wid}/mail/${encodeURIComponent(r.arg)}`);
  if (S.route !== r) return;
  const who = mailPeople(c.messages), last = c.messages[c.messages.length - 1];
  const names = who.length ? who.slice(0, 2).map((p) => p.name || p.address).join(', ') + (who.length > 2 ? ` and ${who.length - 2} more` : '') : 'You';
  head(`<a class="icon" href="#/threads" aria-label="Back to the messages">${ICON.back}</a>`, esc(c.subject),
    `<button class="icon" data-mailarch aria-label="${c.archived ? 'Move to inbox' : 'Archive'}" title="${c.archived ? 'Move to inbox' : 'Archive'}">${ICON.archive}</button>`,
    `${esc(names)} · ${c.messages.length} message${c.messages.length === 1 ? '' : 's'} · ${esc(w.name)}`);
  $('#main').innerHTML = `<div class="mmail"><div class="msgs mailmsgs">${c.messages.map((m, i) => mailMessage(m, i === c.messages.length - 1, i === c.messages.length - 1)).join('')}</div>
    ${c.session ? (last.url ? `<p><a href="${esc(last.url)}" target="_blank" rel="noopener">Answer in ${mailService(last)}</a></p>` : '') : mailReplyBar(c)}</div>`;
  const root = $('#main .msgs');
  mailWire(root, c.messages);
  if (!c.session) mailReplyWire(c);
  root.onclick = (e) => {
    const att = e.target.closest('[data-mailatt]');
    if (!att) return;
    const m = c.messages.find((x) => x.key === att.closest('[data-mk]')?.dataset.mk);
    if (m) window.open(mailAttSrc(m, +att.dataset.mailatt), '_blank', 'noopener');   /* no projector on the phone: a tab of its own */
  };
  $('#mhead [data-mailarch]').onclick = () => guard(async () => {
    await api(`/ws/${r.wid}/mail/${encodeURIComponent(c.key)}/archive${c.archived ? '?back=true' : ''}`, 'POST');
    M.mail.at = 0;   /* the list reads the mail again */
    location.hash = '#/threads';
  });
}

/* ----------------------------------------------------------- a thread */
async function threadOpen() {
  const r = S.route;
  if (r.wid !== 'zero') {
    const w = wsOf(r.wid);
    theme(w.colour);
    head(`<a class="icon" href="#/threads" aria-label="Back to the threads">${ICON.back}</a>`, '', '', '');
  } else { theme(null); zeroHead(null); }
  $('#main').innerHTML = `<div class="mseg marts" id="marts" role="group" aria-label="The thread and its artefacts" hidden></div><details class="mplan" id="plan" hidden></details><div class="msgs" id="msgs" aria-live="polite"></div><div id="martview"></div>`;
  $('#marts').onclick = (e) => { const b = e.target.closest('[data-art]'); if (b) artShow(b.dataset.art); };
  $('#main').onclick = (e) => {
    const p = e.target.closest('[data-proj]');
    if (!p) return;
    openProjection((S.thread?.projections || []).find((y) => y.id === p.dataset.proj));
  };
  composerShow('Reply');
  try { await thread(true); }
  catch (err) {
    if (err.status !== 404) throw err;
    if (r.page === 'zero') { M.chat = ''; localStorage.removeItem('m:chat'); location.hash = '#/'; return; }   /* the chat was deleted */
    $('#msgs').innerHTML = '<div class="mempty">This thread is gone.</div>';
  }
}
/* Read the thread on screen and draw what changed. Called by the renderers (blocks.js, approvals.js…) once an answer
   is sent, as thread.js's thread() is on the desktop page. */
async function thread(fresh, given) {   /* given: the thread as the page holds it, changed by what its turn said (pulse.js) */
  const { wid, arg } = S.route;
  if (!arg || !$('#msgs') || (given && given.id !== arg)) return;
  const t = given || await api(`/ws/${wid}/threads/${arg}`);
  if (S.route.arg !== arg || !$('#msgs')) return;   /* left while it loaded */
  S.thread = t;
  if (fresh) S.last = '';
  artsDraw(t);
  if (wid === 'zero' && S.route.page === 'zero') zeroHead(t);
  else {
    const w = wsOf(wid);
    head(`<a class="icon" href="#/threads" aria-label="Back to the threads">${ICON.back}</a>`, esc(t.title),
      `<a class="icon" href="#/w/${esc(wid)}/browser" aria-label="Browser">${M_ICON.globe}</a>` + (mergeButton(t) ? `<button class="mmerge pill" data-merge>${CONFLICT[t.id] ? 'Fix and merge' : 'Merge'}</button>` : '') + headArchive(t), headSub(t, `${esc(w.num)} ${esc(w.name)}`));
  }
  queueDraw(t);
  replyDraw();
  const { msgs, pieces, plan } = threadParts(t);
  if (msgs + plan === S.last) return;
  const main = $('#main'), first = !S.last, end = main.scrollTop + main.clientHeight >= main.scrollHeight - 120;
  if (!S.last.trim()) $('#msgs').pieces = null;
  S.last = msgs + plan;
  const keep = typing();
  const top = main.scrollTop;
  piecesDraw($('#msgs'), pieces);
  $('#msgs').querySelectorAll('[data-surface]:empty').forEach(surfaceFill);   /* a surface drawn already goes back at once: its field keeps the focus */
  main.scrollTop = top;   /* a message on screen drawn again took the browser's anchor with it, which threw the page near its top */
  keep();
  planDraw(t, plan);
  const path = `/ws/${wid}/threads/${arg}`;
  if ($('#stop')) $('#stop').onclick = () => guard(() => api(path + '/stop', 'POST'));
  if ($('#remodel')) $('#remodel').onchange = () => guard(async () => {
    $('#remodel').disabled = true;
    try { await api(path + '/regenerate', 'POST', { model: $('#remodel').value }); } finally { S.last = ' '; await thread(false); }
  });
  if ($('#startnow')) $('#startnow').onclick = () => guard(async () => { await api(path + '/start', 'POST'); await thread(false); });
  if ($('#archivenow')) $('#archivenow').onclick = () => guard(async () => { if (await archiveThread(wid, S.thread)) leave(); });
  if ($('#suggest')) $('#suggest').onclick = () => composerInsert($('#suggest').dataset.text, true);
  if (first) {   /* opened: at the bottom, and kept there while late layout (surfaces, images, the box) settles, unless the owner scrolls */
    const down = () => { main.scrollTop = main.scrollHeight; };
    let moved = false;
    const stop = () => { moved = true; };
    main.addEventListener('touchstart', stop, { once: true, passive: true });
    main.addEventListener('wheel', stop, { once: true, passive: true });
    down();
    [50, 200, 500, 1000].forEach((ms) => setTimeout(() => { if (!moved && S.thread === t) down(); }, ms));
    requestAnimationFrame(() => { if (!moved && S.thread === t) down(); });
  }
  else if (end) main.scrollTo({ top: main.scrollHeight, behavior: 'smooth' });
}
/* After archiving: Zero's chat starts again, another thread goes back to the list. */
function leave() {
  if (S.route.wid === 'zero' && S.route.page === 'zero') { M.chat = ''; localStorage.removeItem('m:chat'); location.hash = '#/'; return; }
  location.hash = '#/threads';
}
/* The plan, folded at the top of the conversation: how far it is, open for the steps. */
function planDraw(t, plan) {
  const box = $('#plan');
  if (!box) return;
  box.hidden = !plan;
  if (!plan) return;
  const done = t.tasks.filter((k) => k.status === 'done').length, open = box.open;
  box.innerHTML = `<summary><span>Plan</span><span class="mu">${done} of ${t.tasks.length}</span><span class="meter"><span style="width:${Math.round(100 * done / t.tasks.length)}%"></span></span></summary><div class="plan">${plan}</div>`;
  box.open = open;
  box.onclick = (e) => { const b = e.target.closest('[data-unblock]'); if (b) guard(async () => { b.disabled = true; await api(`/ws/${S.route.wid}/records/task/${b.dataset.unblock}`, 'PATCH', { fields: { status: 'done' } }); await thread(false); }); };
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('#mhead [data-merge]');
  if (b && S.thread) guard(() => merge(`/ws/${S.route.wid}/threads/${S.thread.id}`, S.thread, b));
  if (e.target.closest('#mhead [data-archive]') && S.thread) guard(async () => { if (await archiveThread(S.route.wid, S.thread)) leave(); });
});
/* The messages sent while the agent works, waiting for its turn to end. */
function queueDraw(t) {
  const q = t.running ? t.messages.filter((m) => m.pending) : [];
  const html = q.map((m) => `<li><span class="mu">Queued</span> ${esc(m.text || (m.files || []).map((f) => f.name).join(', '))}</li>`).join('');
  $('#queue').hidden = !q.length;
  if ($('#queue').dataset.html !== html) { $('#queue').innerHTML = html; $('#queue').dataset.html = html; }
}

/* ------------------------------------------------------- new thread */
function newPage() {
  theme(null);
  const list = M.data?.workspaces || [];
  const into = S.route.into || M.pick || 'zero';
  head(`<a class="icon" href="#/threads" aria-label="Back to the threads">${ICON.back}</a>`, 'New thread');
  $('#main').innerHTML = `<div class="mnew"><div class="label mu">In</div>
    <div class="mpick" role="radiogroup" aria-label="Workspace">${list.map((w) => `<button role="radio" data-pick="${esc(w.id)}" aria-checked="${w.id === into}" style="--wc:${accent(w.colour)}"><span class="num">${esc(w.num)}</span>${esc(w.name)}</button>`).join('')}</div>
    <div id="mwho"></div>
    <div class="label mu">Model</div>${modelPick()}
    <p class="mu note">Its agent works on it on a branch of its own, and merges it once done.</p></div>`;
  modelBind();
  M.into = list.some((w) => w.id === into) ? into : 'zero';
  $('.mpick').onclick = (e) => {
    const b = e.target.closest('[data-pick]');
    if (!b) return;
    M.into = b.dataset.pick;
    $('.mpick').querySelectorAll('[data-pick]').forEach((x) => x.setAttribute('aria-checked', x === b));
    theme(wsOf(M.into).colour);
    whoPick();
  };
  theme(wsOf(M.into).colour);
  whoPick();
  composerShow('What should it do?');
  $('#say').focus();
}

/* Who the new thread is with, as the desktop's New page asks (agentPicker in agents.js): the workspace's main agent or
   one of its specialists. Shown only where the workspace picked has specialists; a specialist it lacks is let go. */
async function whoPick() {
  const wid = M.into;
  let list = M.agents[wid];
  if (!list) {
    whoDraw([]);
    try { list = M.agents[wid] = (await api(`/ws/${wid}/agents`)).agents || []; } catch (e) { list = []; }
    if (S.route.page !== 'new' || M.into !== wid) return;
  }
  whoDraw(list);
}
function whoDraw(list) {
  const box = $('#mwho');
  if (!box) return;
  if (!list.some((a) => a.id === M.agent)) M.agent = '';
  const who = [{ id: '', name: wsOf(M.into).agent_name || 'Main' }, ...list];
  const cur = who.find((a) => a.id === M.agent);
  box.innerHTML = list.length ? `<div class="label mu">With</div>
    <div class="mpick mwho" role="radiogroup" aria-label="Who the thread is with">${who.map((a) => `<button role="radio" data-with="${esc(a.id)}" aria-checked="${a === cur}">${Life.face(a.name, { size: 18 })}${esc(a.name)}</button>`).join('')}</div>
    ${cur.description ? `<p class="mu note">${esc(cur.description)}</p>` : ''}` : '';
  box.querySelectorAll('[data-with]').forEach((b) => { b.onclick = () => { M.agent = b.dataset.with; whoDraw(list); }; });
}
/* What a new thread's body says of who it is with: nothing for the main agent, and nothing off the New page. */
const whoSent = () => (S.route.page === 'new' && M.agent ? { agent: M.agent } : {});

/* ------------------------------------------------------------ composer */
function composerShow(placeholder) {
  $('#mcompose').hidden = false;
  $('#say').placeholder = placeholder;
  const key = 'm:draft:' + location.hash;   /* what was typed stays, per page, until it is sent */
  $('#say').value = localStorage.getItem(key) || '';
  $('#say').dataset.key = key;
  grow($('#say'));
}
/* Put text in the box: the agent's suggestion uses it, and anything that hears the owner. */
function composerInsert(text, replace = false) {
  const el = $('#say'), at = el.selectionStart ?? el.value.length;
  el.value = replace ? text : el.value.slice(0, at) + (at && !/\s$/.test(el.value.slice(0, at)) ? ' ' : '') + text + el.value.slice(el.selectionEnd ?? at);
  el.dispatchEvent(new Event('input'));
  el.focus();
}
/* `/skill` and `!!command` complete as they are typed, for the workspace the box writes to (commands.js). */
CMD.ws = () => (S.route.page === 'new' ? M.into : S.route.wid) || 'zero';
cmdAttach($('#say'), $('#cmdmenu'));
$('#say').addEventListener('input', () => {
  const el = $('#say');
  grow(el);
  if (el.dataset.key) { if (el.value) localStorage.setItem(el.dataset.key, el.value); else localStorage.removeItem(el.dataset.key); }
  $('#saysend').disabled = M.sending;
});
/* Enter sends only with a keyboard that has a Shift key to make a new line; on a phone's keyboard it makes one. */
$('#say').addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && matchMedia('(pointer: fine)').matches) { e.preventDefault(); $('#mcompose').requestSubmit(); }
});
$('#mcompose').onsubmit = (e) => { e.preventDefault(); guard(() => send($('#say').value)); };
/* Send what was typed: a reply in the thread on screen, or a new thread (Zero's new chat, or the New page). */
async function send(text) {
  text = (text || '').trim();
  if (M.sending || M.files.some((f) => !f.id) || (!text && !M.files.length && !rpList().length)) return;
  const r = S.route, files = M.files.map((f) => f.id), key = $('#say').dataset.key;
  M.sending = true; $('#saysend').disabled = true;
  try {
    if (r.page === 'new' || (r.page === 'zero' && !r.arg)) {
      const wid = r.page === 'new' ? M.into : 'zero';
      const t = await api(`/ws/${wid}/threads`, 'POST', { text, files, ...(M.model ? { model: M.model } : {}), ...whoSent() });
      clearBox(key);
      if (wid === 'zero' && r.page === 'zero') { M.chat = t.id; localStorage.setItem('m:chat', t.id); location.hash = '#/chat'; }
      else { M.pick = wid; localStorage.setItem('m:pick', wid); location.hash = `#/w/${wid}/t/${t.id}`; }
    } else {
      const own = S.thread && S.thread.id === r.arg ? S.thread : null;   /* the answers its cards hold go along (held.js) */
      await api(`/ws/${r.wid}/threads/${r.arg}/messages`, 'POST', { text: heldWith(own, replyWith(text)), files });
      heldClear(own); replyClear();   /* reply.js: the messages and passages it answers */
      clearBox(key);
      await thread(false);
      $('#main').scrollTo({ top: $('#main').scrollHeight, behavior: 'smooth' });
    }
    load().catch(() => {});
  } finally { M.sending = false; $('#saysend').disabled = false; }
}
function clearBox(key) {
  $('#say').value = ''; grow($('#say'));
  if (key) localStorage.removeItem(key);
  M.files = []; drawFiles();
}

/* Files: a photo or a document, uploaded at once into the workspace of the page, attached on send. */
$('#attachfile').onchange = () => {
  const wid = S.route.page === 'new' ? M.into : S.route.wid || 'zero';
  [...$('#attachfile').files].forEach((file) => {
    const f = { name: file.name, size: file.size, type: file.type };
    M.files.push(f); drawFiles();
    fetch(`/api/ws/${wid}/uploads?name=${encodeURIComponent(file.name)}`, { method: 'POST', headers: { 'X-Swim': '1', 'Content-Type': file.type || 'application/octet-stream' }, body: file })
      .then(async (res) => { const d = await res.json(); if (!res.ok) throw new Error(d.detail || res.statusText); Object.assign(f, d); })
      .catch((err) => { M.files = M.files.filter((x) => x !== f); alert(`${file.name}: ${err.message}`); })
      .finally(drawFiles);
  });
  $('#attachfile').value = '';
};
function drawFiles() {
  const box = $('#files');
  box.hidden = !M.files.length;
  box.innerHTML = M.files.map((f, i) => `<span class="file ${f.id ? '' : 'busy'}"${f.id ? ` data-pend="${i}"` : ''}>${ICON.file}<span class="nm">${esc(f.name)}</span><small>${f.id ? fileSize(f.size) : 'Uploading'}</small>
    <button type="button" data-unfile="${i}" aria-label="Remove ${esc(f.name)}">&times;</button></span>`).join('');
  box.querySelectorAll('[data-unfile]').forEach((b) => { b.onclick = () => { M.files.splice(+b.dataset.unfile, 1); drawFiles(); }; });
  const wid = S.route.page === 'new' ? M.into : S.route.wid || 'zero';
  M.files.forEach((f) => { f.src = f.id ? `/api/ws/${wid}/uploads/${encodeURIComponent(f.id)}` : ''; });
  attPending(M.files, box);   /* a tap on one opens it above the box (attachments.js) */
}

/* --------------------------------------------------------------- live */
/* The pulse (pulse.js) says what changed: the lists are read again, at most every M.every, and the thread on screen
   when it changed. */
async function tick(here, only) {
  const r = S.route;
  await load(false);
  if (r.page === 'threads') threadsDraw();
  if (r.page === 'zero' && !r.arg) homeDraw();
  if (r.arg && here && (!only || only.has(r.arg) || (S.thread?.started || []).some((x) => only.has(x.id)))) await thread(false);   /* its own change, or one of a thread it started (its cards) */
}
/* The phone is Zero's from end to end: a thread Zero started in a project always reads as the owner and that project's
   agent, what is sent there goes through Zero, and its card opens it at the phone's own address (across.js). */
function acrossSeat(t) { return !!(t && t.origin); }
function acrossHash(x) { return `#/w/${encodeURIComponent(x.workspace)}/t/${encodeURIComponent(x.id)}`; }

S.dark = localStorage.getItem('mode') ? localStorage.getItem('mode') !== 'light' : matchMedia('(prefers-color-scheme: dark)').matches;
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => { if (!localStorage.getItem('mode')) { S.dark = e.matches; theme(S.route.page === 'thread' ? wsOf(S.route.wid).colour : null); } });
if ('serviceWorker' in navigator && window.isSecureContext) navigator.serviceWorker.register('/m/sw.js', { scope: '/m/' }).catch(() => {});
pulseStart(tick);
guard(render);
