'use strict';

/* ---------------------------------------------------------------- router */
const PAGES = { inbox, thread, mail, new: newThread, tasks, books, calendar, people, knowledge, principles, agents, wsadmin: wsAdmin, day: dayPage };
function parse() {
  const p = location.hash.replace(/^#\/?/, '').split('/').map(decodeURIComponent);
  if (p[2] === 'doctrine') p[2] = 'principles';   /* its old address */
  if (p[0] === 'admin') return { wid: 'zero', page: 'wsadmin', arg: p[1] };   /* Settings: Zero's Preferences */
  if (p[0] === 'day') return { wid: 'zero', page: 'day' };   /* My day, alone: no rail, no bar (day.js) */
  const wid = p[0] === 'w' && p[1] ? p[1] : 'zero';
  if (p[2] === 't' && p[4] && wid === 'zero') return { wid: p[3], seat: 'zero', page: 'thread', arg: p[4] };   /* a thread Zero started in a project, read from Zero (across.js) */
  if (p[2] === 't' && p[3]) return { wid, page: 'thread', arg: p[3] };
  if (p[2] === 'm' && p[3]) return { wid, page: 'mail', arg: p[3] };   /* a conversation of a mailbox (mail.js) */
  if (INBOX_VIEWS.includes(p[2])) return { wid, page: 'inbox', arg: p[2] };
  if (p[2] === 'admin') return { wid, page: 'wsadmin', arg: p[3] };
  if (p[2] === 'resources') return { wid, page: 'wsadmin', arg: 'general' };   /* its old address */
  /* Principles and the Agents list are tabs of Preferences; an agent's own pages (new, import, one agent) stay under /agents */
  if (p[2] === 'principles' || (p[2] === 'agents' && !p[3])) return { wid, page: 'wsadmin', arg: p[2] };
  if (p[2] === 'day' && !PAGES.day) return { wid, page: 'soon', arg: 'day' };   /* a window's page not built yet (windows.js) */
  if (PAGES[p[2]] && p[2] !== 'wsadmin' && partOn((S.workspaces || []).find((w) => w.id === wid), p[2])) return { wid, page: p[2], arg: p[3] };   /* a part switched off: Home */
  return { wid, page: 'inbox' };
}
async function load() {
  const state = await api('/state');
  S.workspaces = state.workspaces; S.modes = state.permission_modes; S.tools = state.tools || {}; S.bank = state.colours || []; S.general = state.general || { agents: [], skills: [] };
  S.apps = state.apps || [];
  S.host = state.host || { local: true, platform: '' };   /* local: this page is on the server's own screen */
  if (state.dev && S.web && state.web !== S.web) location.reload();   /* in dev, a change to the web app shows by itself */
  S.web = state.web;
  S.settings = { preferences: {}, connections: [], keys: [], catalog: [], accounts: { key: false, user: '', accounts: [] }, ...(state.settings || {}) }; S.models = state.models || { sources: [], other: [] }; S.runners = state.runners || []; S.access = state.access || { accounts: {}, connections: {}, keys: {} }; S.auth = state.auth || {};
  S.usage = state.usage || null;
  chime();   /* an approval new since the last look rings (chime.js) */
}
let opened = false;   /* the app's first page: a workspace's Home opened from outside, e.g. a reload */
async function render() {
  S.route = parse(); S.last = ''; S.shown = null;
  document.body.classList.toggle('solo', S.route.page === 'day');
  if (!opened && S.route.page === 'inbox' && !S.route.arg && S.route.wid && stale(S.route.wid)) { opened = true; return location.replace(`#/w/${S.route.wid}/dashboard`); }
  opened = true;
  if (S.route.wid && S.route.page !== 'day') {
    stamp(seatId());
    WHERE[seatId()] = S.route.arg === 'dashboard' && S.route.page === 'inbox' ? base() : location.hash;
    sessionStorage.setItem('where', JSON.stringify(WHERE));
    if (S.route.page === 'inbox') { LISTED[seatId()] = location.hash.replace(/^#\/?/, '#/'); sessionStorage.setItem('listed', JSON.stringify(LISTED)); }   /* where Back goes (core.js, backTo) */
  }
  /* The state is asked again, but a workspace already known is drawn at once from what the last one said: going
     from one to another no longer waits for /api/state before its page asks for its own data. */
  const loading = load();
  if (!S.workspaces?.length || !ws() || !seated()) await loading;
  else loading.then(() => { if (S.shown === location.hash && JSON.stringify(S.workspaces) !== S.drawn && ws()) chrome(); }).catch(() => {});
  if (!ws()) return go('#/w/zero');
  chrome();
  $('#rail .list .ws.on')?.scrollIntoView({ block: 'nearest' });
  /* the projector's own window draws no page behind its projector: only a thread is read, for what it projected */
  try { if (PROJ_ROLE !== 'projector') await (PAGES[S.route.page] || soonPage)(true); else if (S.route.page === 'thread') await thread(true); }
  catch (err) { delete WHERE[seatId()]; $('#main').innerHTML = `<div class="page"><div class="mu">${esc(err.message)}</div></div>`; }
  healthFocus(); healthLine(true);
  if (typeof voiceSeat === 'function') voiceSeat();   /* another workspace: a talk inside a thread pauses (voice.js) */
  projArrive(); projector(); dock(); dockAdd(); chat(true);   /* the projector as this place left it (projector.js) */
  const at = SCROLL[location.hash], main = $('#main');   /* a thread opens at its end, unless it was left scrolled up */
  main.scrollTo(0, typeof at === 'number' ? at : S.route.page === 'thread' ? main.scrollHeight : 0);
  followFrom(main);   /* the page just opened: at its end it follows it (thread.js) */
  S.shown = location.hash;
}
$('#main').addEventListener('scroll', (e) => {
  const m = e.target;
  if (S.shown) SCROLL[S.shown] = m.scrollTop + m.clientHeight >= m.scrollHeight - 40 ? 'end' : m.scrollTop;
});
/* Draw again what may have changed. Called by the pulse (pulse.js), one at a time; `here` says the workspace on
   screen is concerned, and not only the rail; `only` holds the threads that changed in it when nothing else did.
   A failure (the server restarting) is the pulse's to try again. */
async function tick(here, only) {
  if (document.hidden) { await load().catch(() => {}); return; }   /* hidden, only listened to: an approval still rings */
  await load();
  if (JSON.stringify(S.workspaces) !== S.drawn && ws()) chrome();   /* against what the rail shows: a click may have loaded already */
  const chip = usageChip();
  if ($('#usage') && $('#usage').dataset.html !== chip) { $('#usage').innerHTML = chip; $('#usage').dataset.html = chip; }
  dock(); place(); picker(); gitBar(); healthLine(); if (typeof lockSync === 'function') lockSync();
  await dockView();
  if (here && S.route.page === 'inbox' && PROJ_ROLE !== 'projector') await inbox(false);
  if (here && S.route.page === 'mail' && typeof mailLive === 'function') await mailLive(only);   /* new messages of the conversation on screen (mailwatch.js) */
  if (here && S.route.page === 'calendar' && !document.activeElement?.matches?.('input')) await calendar(false);
  if (here && S.route.page === 'thread') {
    if (only && !only.has(S.route.arg) && !(S.thread?.started || []).some((x) => only.has(x.id))) await threadList();   /* another thread's change: the list beside shows it, this thread is not read again */
    else await thread(false);
  }
  if ($('#auth')) refreshSignin();
}
window.addEventListener('hashchange', render);
pulseStart(tick);
render();
