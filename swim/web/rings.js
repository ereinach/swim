/* Rings: the reminders of the owner's meetings (rings.py), wherever they are in Swim. Each shows just above the
   message box and on the screensaver, and once as a notification of the Mac. A click opens the event in its
   workspace's Calendar, on the right; Join (the camera) opens the meeting straight in that workspace's browser. Asked every 15 seconds.
   Loaded before core.js, whose helpers it uses when it draws. */
'use strict';

const RG = { list: [], in: [] };   /* in: the meetings open in a browser pane now (the desktop window's word) */

/* Once per reminder across every window of Swim (the main one, the projector's, the day's, a tab): each runs this file and
   shares the browser's storage, so what was done is read there afresh each time, never from a copy made when the page loaded.
   True the first time a key is claimed under that name. */
function ringOnce(name, k) {
  let had;
  try { had = JSON.parse(localStorage.getItem(name) || '[]'); } catch (err) { had = []; }
  if (had.includes(k)) return false;
  localStorage.setItem(name, JSON.stringify([...had, k].slice(-200)));
  return true;
}
const RG_CAM = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="6" width="14" height="12" rx="2"/><path d="m16 10 6-4v12l-6-4z"/></svg>';
const RG_LINK = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 3h7v7"/><path d="M10 14 21 3"/><path d="M21 14v7H3V3h7"/></svg>';

/* How long a reminder stays, from when it first showed: 5 seconds when the meeting is more than 5 minutes away, 10 when it is in
   the next 5, and it stays while it is in the next 2 minutes or has started. Join shows only in the 5 minutes before. */
const RG_SEEN = {};
const ringLeft = (r) => (new Date(r.start) - Date.now()) / 60000;
function ringShown(r) {
  const k = `${r.id}#${r.at}`, left = ringLeft(r);
  if (left <= 2) return true;
  const t = RG_SEEN[k] || (RG_SEEN[k] = { at: Date.now(), wait: left > 5 ? 5000 : 10000 });
  return Date.now() - t.at < t.wait;
}

/* A meeting the owner has joined rings no more: its address is open in a pane of the browser, floating or not (Meet adds
   ?authuser=… to its address: the same page whatever its query says). */
function ringSame(a, b) {
  try { const x = new URL(a), y = new URL(b); return x.origin === y.origin && x.pathname.replace(/\/$/, '').toLowerCase() === y.pathname.replace(/\/$/, '').toLowerCase(); } catch (err) { return false; }
}
function ringJoined(r) {
  if (!r.join) return false;
  const here = typeof B !== 'undefined' && B.state ? [B.state.url] : [];   /* the pane on screen, for a window too old to be asked */
  return [...RG.in, ...here].some((u) => u && ringSame(u, r.join));
}
async function ringsIn() {
  const d = window.swimDesktop;
  if (!d || !d.browser || !d.browser.meetings) return;
  try { RG.in = (await d.browser.meetings()) || []; } catch (err) { RG.in = []; }
}

function ringWhen(r) {
  const min = Math.round((new Date(r.start) - Date.now()) / 60000);
  return min > 1 ? `in ${min} min` : min >= 0 ? (min === 1 ? 'in 1 min' : 'now') : `started ${-min} min ago`;
}
function ringHtml(r) {
  const w = (S.workspaces || []).find((x) => x.id === r.workspace) || {};
  const near = ringLeft(r) <= 5;
  const go = !near ? '' : r.join ? `<button class="rgjoin" data-rgjoin="${esc(r.id)}" title="${esc(r.join)}">${RG_CAM}Join</button>`
    : r.link ? `<button class="rgjoin" data-rgjoin="${esc(r.id)}" title="Open in Google">${RG_LINK}Open</button>` : '';
  return `<div class="rgcard" data-rg="${esc(r.id)}">
    <button class="rgopen" data-rgopen="${esc(r.id)}" title="Open the event in ${esc(w.name || 'Zero')}"><span class="num" style="background:${pureOf(w.colour)};color:${onPureOf(w.colour)}">${esc(w.num || '00')}</span>
      <b>${esc(r.title)}</b><span class="mu">${esc(ringWhen(r))}</span></button>${go}
    <button class="icon rgx" data-rgx="${esc(r.id)}" aria-label="Dismiss">×</button></div>`;
}

/* above the message box when there is one, else at the bottom of the screen; and in the screensaver's foot */
function ringsDraw() {
  const html = RG.list.filter((r) => !ringJoined(r) && ringShown(r)).map(ringHtml).join('');
  let box = $('#rings');
  if (!box) { box = document.createElement('div'); box.id = 'rings'; box.setAttribute('role', 'region'); box.setAttribute('aria-label', 'Meetings'); box.setAttribute('aria-live', 'polite'); document.body.append(box); }
  if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; }
  const dock = $('#dock'), r = dock && !dock.hidden ? dock.getBoundingClientRect() : null;
  /* as wide as the message box, but never so narrow that Join spills out (a box squeezed by the projector), and on screen */
  const width = Math.min(innerWidth - 16, r && r.width ? Math.min(Math.max(r.width, 380), 560) : 420);
  box.style.bottom = `${r && r.height ? innerHeight - r.top + 8 : 16}px`;
  box.style.left = `${Math.max(8, Math.min(r && r.width ? r.left : 16, innerWidth - width - 8))}px`;
  box.style.width = `${width}px`;
  const foot = document.querySelector('.soup.saver .soup-foot');
  if (foot) {
    let s = foot.querySelector('.soup-rings');
    if (!s) { s = document.createElement('div'); s.className = 'soup-rings'; foot.prepend(s); }
    if (s.dataset.html !== html) { s.innerHTML = html; s.dataset.html = html; }
    s.hidden = !html;
  }
}

function ringTell(r) {
  const k = `${r.id}#${r.at}`;
  if (!('Notification' in window) || Notification.permission !== 'granted' || !ringOnce('rung', k)) return;
  /* silent: the chime below is the one sound; the system's own would ring a second time */
  const n = new Notification(r.title, { body: `${ringWhen(r)}${r.join ? ' · click to open, then Join' : ''}`, tag: k, silent: true, requireInteraction: r.at <= 2 });
  n.onclick = () => { window.focus(); ringOpen(r); n.close(); };
}

/* Each reminder rings once out loud (chime.js), notifications allowed or not, in one window only, and not again after a
   reload. Several reminders come at once: one chime. */
function ringSound() {
  const fresh = RG.list.filter((r) => !ringJoined(r)).map((r) => `${r.id}#${r.at}`).filter((k) => ringOnce('rung-heard', k));
  if (fresh.length && typeof chimePlay === 'function') chimePlay('meeting');
}

/* the event, opened on the right of its workspace's Calendar (calpanel.js picks it up) */
function ringOpen(r) {
  sessionStorage.setItem('cal:open', JSON.stringify({ uid: r.uid, key: r.key, start: r.start }));
  const to = `#/w/${r.workspace}/calendar/${r.monday}`;
  if (location.hash === to && typeof calendar === 'function') guard(() => calendar());
  else go(to);
}

/* Join: the meeting opens straight in the projector's browser of the workspace it belongs to (its own sign-ins). */
function ringJoin(r) {
  const url = r.join || r.link;
  if (url) browserIn(r.workspace, url);
}

async function ringsLoad() {
  try { RG.list = await api('/rings'); } catch (err) { return; }   /* server restarting: next time */
  RG.list.filter((r) => !ringJoined(r)).forEach(ringTell);   /* joined already: no notification */
  ringSound();
  ringsDraw();
}

document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-rgopen],[data-rgjoin],[data-rgx]');
  if (!b) return;
  const id = b.dataset.rgopen || b.dataset.rgjoin || b.dataset.rgx, r = RG.list.find((x) => x.id === id);
  if (!r) return;
  e.stopPropagation();
  if (b.dataset.rgjoin) return ringJoin(r);
  if (b.dataset.rgopen) return ringOpen(r);
  guard(async () => { await api(`/rings/${encodeURIComponent(r.id)}`, 'POST', { at: r.at }); await ringsLoad(); });
}, true);

setInterval(ringsLoad, 15000);
setInterval(() => ringsIn().then(ringsDraw), 1000);   /* follows the message box as it moves, the minutes as they pass, and the meetings joined */
setTimeout(ringsLoad, 700);
