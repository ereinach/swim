/* Mail triaged from the list, as in Gmail: on a mail row, on hover or keyboard focus, Archive, Mark read or unread and
   Snooze in place of its time; a checkbox at its left selects it (Shift-click a range), and a bar above the list acts
   on the selection: Archive, Mark read, Mark unread, Snooze, Move to a panel. One call for the lot
   (`POST …/mail/batch`, mailbatch.py). Done at once here: the row leaves (or turns read) before the server answers, and
   comes back with the error when it refused; an Undo shows a few seconds. The list is drawn again at every pulse: the
   selection and what is on its way are kept here, by conversation, and every row is drawn from them.
   Snooze (mailsnooze.py): Later today, Tomorrow 8:00, Monday 8:00, or a time picked; kept by Swim, never on Gmail.
   Loaded after mail.js; mail.js's mailRow calls mailTriageLine, inbox.js calls mailTriageDrawn after each redraw. */
'use strict';

const TRI = { sel: new Set(), gone: new Set(), read: new Map(), anchor: '', focus: '', wid: '' };
const TRI_ICON = {
  read: '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M1.5 6.5 8 2.5l6.5 4V13a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1z" fill="none" stroke="currentColor"/><path d="M2 7l6 4 6-4" fill="none" stroke="currentColor"/></svg>',
  snooze: '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><circle cx="8" cy="8.5" r="5.5" fill="none" stroke="currentColor"/><path d="M8 5.5v3l2 1.5" fill="none" stroke="currentColor" stroke-linecap="round"/></svg>',
  unsnooze: '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><circle cx="8" cy="8.5" r="5.5" fill="none" stroke="currentColor"/><path d="M8 5.5v3l2 1.5M3 3l10 11" fill="none" stroke="currentColor" stroke-linecap="round"/></svg>',
};
const TRI_UNDO = { archive: 'unarchive', unarchive: 'archive', read: 'unread', unread: 'read', snooze: 'unsnooze' };
const TRI_SAID = { archive: 'Archived', unarchive: 'Moved to the inbox', read: 'Marked read', unread: 'Marked unread', snooze: 'Snoozed', unsnooze: 'Unsnoozed', move: 'Moved' };

/* The times a snooze offers, from `now`: Later today (three hours on, on the hour, while it is still today), Tomorrow
   8:00, Monday 8:00 (the next Monday). Pure: tested in tests/desktop/mailtriage.test.js. */
function snoozeTimes(now = new Date()) {
  const at = (d, h) => { const x = new Date(d); x.setHours(h, 0, 0, 0); return x; };
  const out = [];
  const later = new Date(now.getTime() + 3 * 3600e3);
  if (later.getMinutes() || later.getSeconds() || later.getMilliseconds()) later.setHours(later.getHours() + 1, 0, 0, 0);
  if (later.toDateString() === now.toDateString()) out.push({ label: 'Later today', at: later });
  const tomorrow = at(new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1), 8);
  out.push({ label: 'Tomorrow', at: tomorrow });
  const days = (8 - now.getDay()) % 7 || 7;   /* to the next Monday, a week on when today is one */
  const monday = at(new Date(now.getFullYear(), now.getMonth(), now.getDate() + days), 8);
  if (monday.getTime() !== tomorrow.getTime()) out.push({ label: 'Monday', at: monday });
  return out;
}
/* A local time as ISO with its offset, as the server keeps it. */
function snoozeIso(d) {
  const p = (n) => String(Math.abs(n)).padStart(2, '0'), off = -d.getTimezoneOffset();
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:00${off >= 0 ? '+' : '-'}${p(Math.trunc(off / 60))}:${p(off % 60)}`;
}
/* Shift-click: the keys between the anchor and the one clicked, both in, in the order the list shows them. */
function triRange(order, from, to) {
  const a = order.indexOf(from), b = order.indexOf(to);
  if (a < 0 || b < 0) return [to];
  return order.slice(Math.min(a, b), Math.max(a, b) + 1);
}
const snoozeWhen = (iso) => `${when(iso, true)}`;
const triInSnoozed = () => S.route.page === 'inbox' && S.route.arg === 'messages' && localStorage.getItem(panelKey(S.route.wid)) === 'snoozed';
const triArchivedView = () => S.route.page === 'inbox' && S.route.arg === 'archived';

function triSame() {   /* the selection is a workspace's: another one starts empty */
  if (TRI.wid !== S.route.wid) { TRI.sel.clear(); TRI.anchor = ''; TRI.wid = S.route.wid; }
}

/* One mail row: its checkbox, the row (read or unread as last asked), its icons and, in Zero, Filter out. */
function mailTriageLine(c) {
  triSame();
  if (TRI.gone.has(c.key)) return '';
  const read = TRI.read.has(c.key) ? !TRI.read.get(c.key) : c.unread;
  const s = c.snoozed || {};
  const mark = s.back === 'time' ? `Back from snooze (${snoozeWhen(s.until)})` : s.back === 'message' ? 'Back from snooze: a new message'
    : s.until ? `Snoozed until ${snoozeWhen(s.until)}` : '';
  const row = mailRowButton({ ...c, unread: read, focus: mark || c.focus });
  const on = TRI.sel.has(c.key), k = esc(c.key), subj = esc(c.subject);
  const archived = triArchivedView();
  const acts = [
    `<button class="icon" data-tri="${archived ? 'unarchive' : 'archive'}" title="${archived ? 'Move to inbox' : 'Archive'}" aria-label="${archived ? 'Move to inbox' : 'Archive'}: ${subj}">${ICON.archive}</button>`,
    read ? `<button class="icon" data-tri="read" title="Mark as read" aria-label="Mark as read: ${subj}">${TRI_ICON.read}</button>`
      : `<button class="icon" data-tri="unread" title="Mark as unread" aria-label="Mark as unread: ${subj}">${MAIL_ICON.replace(/"12"/g, '"16"')}</button>`,
    archived ? '' : s.until && !s.back ? `<button class="icon" data-tri="unsnooze" title="Unsnooze" aria-label="Unsnooze: ${subj}">${TRI_ICON.unsnooze}</button>`
      : `<button class="icon" data-trisnooze title="Snooze" aria-label="Snooze: ${subj}" aria-haspopup="menu">${TRI_ICON.snooze}</button>`,
    S.route.wid === 'zero' ? `<button class="icon mailoutrow" data-mailout="${k}" title="Filter out: keep mail like this out of Zero" aria-label="Filter out ${subj}">${FUNNEL_ICON}</button>` : '',
  ].join('');
  return `<div class="mailline tri${on ? ' sel' : ''}${s.back ? ' back' : ''}" data-ck="${k}"><input type="checkbox" class="trisel" data-trisel="${k}"${on ? ' checked' : ''} aria-label="Select: ${subj}">${row}<span class="triacts">${acts}</span></div>`;
}

const triLines = () => [...document.querySelectorAll('#list .mailline[data-ck]')];
const triLine = (ck) => document.querySelector(`#list .mailline[data-ck="${CSS.escape(ck)}"]`);

/* Do one thing to these conversations: shown at once, sent in one call, put back with the error when refused. */
async function triAct(keys, did, extra = {}, undo = true) {
  if (!keys.length) return;
  const wid = S.route.wid;
  const leaves = did === 'archive' || did === 'snooze' || did === 'move' || (did === 'unsnooze' && triInSnoozed()) || (did === 'unarchive' && triArchivedView());
  for (const k of keys) {
    TRI.sel.delete(k);
    if (leaves) { TRI.gone.add(k); triLine(k)?.remove(); }
    else if (did === 'read' || did === 'unread') {
      TRI.read.set(k, did === 'read');
      triLine(k)?.querySelector('.mailrow')?.classList.toggle('unread', did === 'unread');
    }
  }
  triBar();
  let got;
  try { got = await api(`/ws/${wid}/mail/batch`, 'POST', { keys, do: did, ...extra }); } catch (err) { got = { done: [], failed: Object.fromEntries(keys.map((k) => [k, err.message])) }; }
  const failed = Object.keys(got.failed || {});
  const settle = () => { for (const k of keys) { TRI.gone.delete(k); TRI.read.delete(k); } };
  if (failed.length) {
    settle();
    triToast(`Could not do it for ${failed.length} conversation${failed.length === 1 ? '' : 's'}: ${got.failed[failed[0]]}`);
  } else {
    const n = got.done.length, back = TRI_UNDO[did];
    triToast(`${TRI_SAID[did]}${did === 'snooze' ? ` until ${snoozeWhen(extra.until)}` : ''}${n > 1 ? `: ${n} conversations` : ''}`,
      undo && back && n ? () => triAct(got.done, back, {}, false) : null);
  }
  if (S.route.page === 'inbox' && S.route.wid === wid) await inbox(false).catch(() => {});
  settle();
}

/* A few seconds at the bottom of the screen, with Undo when the thing can be undone. */
let triToastTimer;
function triToast(text, undo) {
  let t = $('#tritoast');
  if (!t) { t = document.createElement('div'); t.id = 'tritoast'; t.setAttribute('role', 'status'); document.body.appendChild(t); }
  t.innerHTML = `<span>${esc(text)}</span>${undo ? '<button class="link" id="triundo">Undo</button>' : ''}<button class="icon" id="trix" aria-label="Close">×</button>`;
  t.classList.add('on');
  const hide = () => { t.classList.remove('on'); clearTimeout(triToastTimer); };
  clearTimeout(triToastTimer);
  triToastTimer = setTimeout(hide, undo ? 6000 : 8000);
  $('#trix').onclick = hide;
  if (undo) $('#triundo').onclick = () => { hide(); undo(); };
}

/* The snooze menu, under the button that opened it. */
function triSnoozeMenu(anchor, keys, done = () => {}) {
  $('#trimenu')?.remove();
  const m = document.createElement('div');
  m.id = 'trimenu'; m.setAttribute('role', 'menu');
  const opts = snoozeTimes();
  const pad = (n) => String(n).padStart(2, '0'), d = opts[0].at;
  const local = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00`;
  m.innerHTML = `<div class="label mu">Snooze until</div>${opts.map((o, i) => `<button role="menuitem" data-at="${i}"><span>${esc(o.label)}</span><span class="mu">${esc(when(o.at.toISOString(), true))}</span></button>`).join('')}
    <div class="pick"><label class="mu" for="tripick">Pick a time</label><input id="tripick" type="datetime-local" value="${local}"><button class="pill" id="tripickgo">Snooze</button></div>`;
  document.body.appendChild(m);
  const r = anchor.getBoundingClientRect();
  m.style.top = `${Math.min(r.bottom + 6, innerHeight - m.offsetHeight - 8)}px`;
  m.style.left = `${Math.max(8, Math.min(r.right - m.offsetWidth, innerWidth - m.offsetWidth - 8))}px`;
  const close = () => { m.remove(); document.removeEventListener('mousedown', out, true); document.removeEventListener('keydown', esc_, true); };
  const out = (e) => { if (!m.contains(e.target)) close(); };
  const esc_ = (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(); anchor.focus(); } };
  document.addEventListener('mousedown', out, true);
  document.addEventListener('keydown', esc_, true);
  const go_ = (at) => { close(); done(at); triAct(keys, 'snooze', { until: snoozeIso(at) }); };
  m.querySelectorAll('[data-at]').forEach((b) => { b.onclick = () => go_(opts[+b.dataset.at].at); });
  $('#tripickgo').onclick = () => {
    const at = new Date($('#tripick').value);
    if (isNaN(at) || at <= new Date()) { $('#tripick').focus(); return; }
    go_(at);
  };
  m.querySelector('[data-at]')?.focus();
}

/* The bar above the list while something is selected. */
function triBar() {
  const list = $('#list');
  if (!list) return;
  let bar = $('#tribar');
  const all = triLines().map((l) => l.dataset.ck);
  for (const k of [...TRI.sel]) if (!all.includes(k)) TRI.sel.delete(k);   /* what left the list leaves the selection */
  if (!TRI.sel.size) { bar?.remove(); return; }
  if (!bar) { bar = document.createElement('div'); bar.id = 'tribar'; list.parentElement.insertBefore(bar, list); }
  const n = TRI.sel.size, every = n === all.length, archived = triArchivedView();
  const panels = INBOX_PANELS.filter(([p]) => p !== 'other' && p !== 'snoozed');
  const html = `<label class="inline triall"><input type="checkbox" id="triall"${every ? ' checked' : ''}> ${every ? 'All selected' : `Select all ${all.length}`}</label>
    <span class="cond">${n} selected</span>
    <button data-trib="${archived ? 'unarchive' : 'archive'}">${archived ? 'Move to inbox' : 'Archive'}</button><button data-trib="read">Mark read</button><button data-trib="unread">Mark unread</button>
    ${archived ? '' : '<button id="tribsnooze" aria-haspopup="menu">Snooze</button>'}
    <select id="tribmove" aria-label="Move to a panel"><option value="">Move to…</option>${panels.map(([p, l]) => `<option value="${esc(p)}">${esc(l)}</option>`).join('')}</select>
    <button class="icon" id="tribx" title="Clear the selection" aria-label="Clear the selection">×</button>`;
  if (bar.dataset.html !== html) { bar.innerHTML = html; bar.dataset.html = html; }
  const sel = () => [...TRI.sel];
  bar.querySelectorAll('[data-trib]').forEach((b) => { b.onclick = () => triAct(sel(), b.dataset.trib); });
  $('#triall').onchange = (e) => { if (e.target.checked) all.forEach((k) => TRI.sel.add(k)); else TRI.sel.clear(); triPaint(); };
  $('#tribx').onclick = () => { TRI.sel.clear(); triPaint(); };
  if ($('#tribsnooze')) $('#tribsnooze').onclick = (e) => triSnoozeMenu(e.currentTarget, sel());
  $('#tribmove').onchange = (e) => { const p = e.target.value; e.target.value = ''; if (p) triAct(sel(), 'move', { panel: p }); };
}
/* The checkboxes as the selection says, without drawing the list again. */
function triPaint() {
  for (const l of triLines()) { const on = TRI.sel.has(l.dataset.ck); l.classList.toggle('sel', on); l.querySelector('.trisel').checked = on; }
  document.body.classList.toggle('trisel-on', TRI.sel.size > 0);
  triBar();
}

/* After each redraw of the list (inbox.js): the bar, and the focus put back on the row or icon the owner was on. */
function mailTriageDrawn() {
  triSame();
  triPaint();
  if (TRI.focus && (document.activeElement === document.body || !document.activeElement)) {
    const [ck, what] = TRI.focus.split('\n');
    const l = triLine(ck);
    (l && (what ? l.querySelector(what) : l.querySelector('.mailrow')))?.focus({ preventScroll: true });
  }
}
document.addEventListener('focusin', (e) => {
  const l = e.target.closest?.('#list .mailline[data-ck]');
  if (!l) { if (!e.target.closest?.('#trimenu, #tritoast')) TRI.focus = ''; return; }
  const t = e.target;
  TRI.focus = `${l.dataset.ck}\n${t.dataset.tri ? `[data-tri="${t.dataset.tri}"]` : t.hasAttribute('data-trisnooze') ? '[data-trisnooze]' : t.classList.contains('trisel') ? '.trisel' : ''}`;
});

document.addEventListener('click', (e) => {
  const box = e.target.closest('[data-trisel]');
  if (box) {
    triSame();
    const ck = box.dataset.trisel;
    const keys = e.shiftKey && TRI.anchor ? triRange(triLines().map((l) => l.dataset.ck), TRI.anchor, ck) : [ck];
    const on = box.checked;
    keys.forEach((k) => (on ? TRI.sel.add(k) : TRI.sel.delete(k)));
    TRI.anchor = ck;
    triPaint();
    return;
  }
  const act = e.target.closest('#list [data-tri]');
  if (act) { e.preventDefault(); triAct([act.closest('.mailline').dataset.ck], act.dataset.tri); return; }
  const sn = e.target.closest('#list [data-trisnooze]');
  if (sn) { e.preventDefault(); triSnoozeMenu(sn, [sn.closest('.mailline').dataset.ck]); }
});

/* On a conversation's page: Snooze beside Archive, or Unsnooze when it is snoozed (mail.js calls it once drawn). */
function mailSnoozeButton(c) {
  const arch = $('#mailarchive');
  if (!arch || c.archived || $('#mailsnooze')) return;
  const snoozed = c.snooze && c.snooze.until && new Date(c.snooze.until) > new Date();
  arch.insertAdjacentHTML('afterend', snoozed
    ? `<button id="mailsnooze" title="Snoozed until ${esc(snoozeWhen(c.snooze.until))}: back in the inbox now">Unsnooze</button>`
    : '<button id="mailsnooze" aria-haspopup="menu" title="Out of the lists until the time you pick: Swim keeps it, your mailbox is not changed">Snooze</button>');
  const wid = S.route.wid;
  $('#mailsnooze').onclick = (e) => {
    if (snoozed) return guard(async () => { await api(`/ws/${wid}/mail/batch`, 'POST', { keys: [c.key], do: 'unsnooze' }); go(base()); });
    triSnoozeMenu(e.currentTarget, [c.key], () => go(base()));
  };
}
