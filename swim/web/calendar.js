/* Alerts: the owner's events that came due (clock.py), in every workspace. Each shows top right until it
   is answered (dismissed, snoozed, done), and once as a notification of the browser, which the desktop
   app makes a notification of the Mac. Asked for every 15 seconds, even while the page is hidden:
   that is when a notification matters.
   Loaded before core.js, whose helpers ($, esc, api, go, guard) it uses when it draws. */
'use strict';

const AL = { list: [], told: new Set(JSON.parse(localStorage.getItem('alerted') || '[]')) };
const alertKey = (a) => `${a.workspace}/${a.id}@${a.fired}`;

function alertWhen(start) {
  const d = new Date(start.length === 10 ? start + 'T09:00' : start);
  const day = d.toDateString() === new Date().toDateString() ? 'Today' : d.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' });
  return start.length === 10 ? day : `${day} ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false })}`;
}
function alertWs(a) {
  const w = (S.workspaces || []).find((x) => x.id === a.workspace);
  return w && a.workspace !== S.route?.wid ? ` · ${esc(w.name)}` : '';
}

function alertsDraw() {
  const box = $('#alerts');
  if (!box) return;
  const html = AL.list.map((a) => `<div class="alert" data-al="${esc(a.workspace)}/${esc(a.id)}">
      <b>${esc(a.title)}</b><div class="cond mu">${a.late ? 'Missed: ' : ''}${esc(alertWhen(a.start))}${alertWs(a)}</div>
      ${a.note ? `<div class="note">${esc(a.note)}</div>` : ''}
      <div class="inline"><button class="pill" data-do="done">Done</button><button data-do="snooze" data-min="10">10 min</button>
        <button data-do="snooze" data-min="60">1 hour</button>${a.thread ? '<button data-do="open">Open thread</button>' : ''}<button data-do="seen">Dismiss</button></div></div>`).join('');
  if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; }
}

function alertTell(a) {
  if (AL.told.has(alertKey(a)) || !('Notification' in window) || Notification.permission === 'default') return;   /* not asked yet: told once it is */
  AL.told.add(alertKey(a));
  localStorage.setItem('alerted', JSON.stringify([...AL.told].slice(-200)));
  if (Notification.permission !== 'granted') return;
  const n = new Notification(a.title, { body: [alertWhen(a.start), a.note].filter(Boolean).join(' · '), tag: alertKey(a), silent: muted() });
  n.onclick = () => { window.focus(); if (a.thread) go(`#/w/${a.workspace}/t/${a.thread}`); n.close(); };
}

async function alertsLoad() {
  try { AL.list = await api('/alerts'); } catch (err) { return; }   /* server restarting: next time */
  AL.list.forEach(alertTell);
  alertsDraw();
}

document.addEventListener('click', (e) => {
  const b = e.target.closest('#alerts [data-do]');
  if (!b) return;
  const [wid, id] = b.closest('[data-al]').dataset.al.split('/'), a = AL.list.find((x) => x.workspace === wid && x.id === id);
  guard(async () => {
    if (b.dataset.do === 'open') go(`#/w/${wid}/t/${a.thread}`);
    await api(`/ws/${wid}/alerts/${id}`, 'POST', { do: b.dataset.do === 'open' ? 'seen' : b.dataset.do, minutes: +b.dataset.min || 10 });
    await alertsLoad();
  });
});
/* the browser lets a page ask for notifications only from a click */
document.addEventListener('pointerdown', () => {
  if ('Notification' in window && Notification.permission === 'default') Notification.requestPermission().then(() => AL.list.forEach(alertTell));
}, { once: true });

setInterval(alertsLoad, 15000);
setTimeout(alertsLoad, 500);
