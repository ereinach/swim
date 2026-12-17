/* H2H: the replies Swim prepared by itself (swim/h2h.py, a workspace's H2H slider on Drafts) and that wait for the
   owner. Each is told once as a notification of the browser, which the desktop app makes a notification of the Mac:
   "Reply ready for Jane Park"; a click opens its thread, where the email card is. The lists mark them too
   (`readyTag`: the Inbox's row, the thread's row, here and on the phone). Asked every 20 seconds, as the meetings are.
   Loaded before core.js, whose helpers it uses when it runs. */
'use strict';

const H2H = { list: [], told: new Set(JSON.parse(localStorage.getItem('h2h-told') || '[]')) };
const READY_ICON = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>';
const readyTag = (on) => (on ? `<span class="readytag" title="A reply is ready for you to read and send">${READY_ICON}Reply ready</span>` : '');
const h2hHash = (r) => `#/w/${r.workspace}/t/${r.thread}`;

function h2hTell(r) {
  const k = `${r.workspace}/${r.thread}@${r.at}`;
  if (H2H.told.has(k) || !('Notification' in window) || Notification.permission !== 'granted') return;   /* not allowed yet: told once it is */
  H2H.told.add(k);
  localStorage.setItem('h2h-told', JSON.stringify([...H2H.told].slice(-200)));
  const n = new Notification(`Reply ready for ${r.name || 'your correspondent'}`, { body: [r.subject, r.wname].filter(Boolean).join(' · '), tag: k, silent: muted() });
  n.onclick = () => { window.focus(); (typeof go === 'function' ? go : (h) => { location.hash = h; })(h2hHash(r)); n.close(); };
}

async function h2hLoad() {
  try {
    const got = await (await fetch('/api/h2h/ready', { headers: { 'X-Swim': '1' } })).json();
    H2H.list = got.ready || [];
    H2H.list.forEach(h2hTell);
  } catch { /* the server is restarting: asked again */ }
}
if (location.pathname !== '/quick') { setTimeout(h2hLoad, 3000); setInterval(h2hLoad, 20000); }
