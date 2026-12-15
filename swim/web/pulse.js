'use strict';

/* ---------------------------------------------------------------- the pulse
   The server says what changed (GET /api/events, pulse.py) and the page refreshes then, instead of asking for
   everything every second and a half. One refresh runs at a time, and no sooner than PULSE.gap after the last.
   It is told which threads changed, when only threads did in the workspace on screen: the page reads no other again.
   What the server cannot announce (git touched from outside, a terminal that ends by itself, the usage) is caught
   by a full refresh every PULSE.safety. While the stream is down (a restart, an older server) the page asks as before. */
const PULSE = { src: null, gap: 400, old: 1500, safety: 10000, wait: null, last: 0, full: 0, all: false, far: [], ws: new Set(), threads: new Set(), rest: new Set(), refresh: null };

/* Ask for a refresh: of what `ev` names ({ ws: [workspace ids], threads: [thread ids], rest: [the workspaces where
   something else than a thread changed] }, '' for any workspace), or of everything without it. */
function pulseAsk(ev) {
  if (!ev || ev.ws.includes('')) PULSE.all = true;
  else {
    ev.ws.forEach((w) => PULSE.ws.add(w));
    (ev.threads || []).forEach((t) => PULSE.threads.add(t));
    (ev.rest || ev.ws).forEach((w) => PULSE.rest.add(w));   /* an older server does not say: anything may have changed */
  }
  if (PULSE.wait) return;   /* one is waiting or running: it takes this with it, or runs again after */
  PULSE.wait = setTimeout(pulseRun, Math.max(0, PULSE.last + PULSE.gap - Date.now()));
}
async function pulseRun() {
  /* a change elsewhere moves the rail only, not the page on screen. Elsewhere is not: the project of a thread read from Zero,
     Zero while such a thread is on screen (its list beside), and the projects where Zero's thread on screen started work (its cards). */
  const near = [S.route.wid, S.route.seat, ...((S.route.arg && S.thread?.id === S.route.arg && S.thread.started) || []).map((x) => x.workspace), ...(seatId() === 'zero' ? PULSE.far : [])];   /* far: the projects of the threads Zero's lists show (inbox.js, thread.js) */
  const here = PULSE.all || near.some((w) => w && PULSE.ws.has(w));
  if (PULSE.all) PULSE.full = Date.now();
  const only = PULSE.all || near.some((w) => w && PULSE.rest.has(w)) ? null : new Set(PULSE.threads);   /* the threads that changed here, when nothing else did */
  PULSE.all = false; PULSE.ws.clear(); PULSE.threads.clear(); PULSE.rest.clear();
  try { await PULSE.refresh(here, only); } catch (err) { /* server restarting: the next one tries again */ }
  PULSE.last = Date.now(); PULSE.wait = null;
  if (PULSE.all || PULSE.ws.size) pulseAsk({ ws: [] });
}
function pulseOpen() {
  if (PULSE.src || document.hidden || !window.EventSource) return;
  PULSE.src = new EventSource('/api/events');
  PULSE.src.onopen = () => pulseAsk();   /* what changed while it was closed is not known */
  PULSE.src.onmessage = (e) => {
    let ev;
    try { ev = JSON.parse(e.data); } catch (err) { pulseAsk(); return; }
    if (ev.live) pulseLive(ev.live);
    if (!ev.live || ev.ws.length) pulseAsk(ev);   /* what a turn says as it goes changes that one message, nothing is read again */
  };
  PULSE.src.onerror = () => { if (PULSE.src && PULSE.src.readyState === EventSource.CLOSED) pulseClose(); };   /* refused: it will not come back by itself */
}
/* What a running turn says as it goes (store.live on the server): the reply being written and what the agent does, for the
   thread on screen, drawn from what the page holds with those fields changed, without asking the server. */
function pulseLive(said) {
  const t = S.thread, now = t && said[t.id];
  if (!now || !t.running || typeof thread !== 'function') return;
  const { ws, ...fields } = now;
  thread(false, { ...t, ...fields }).catch(() => {});
}
function pulseClose() { if (PULSE.src) PULSE.src.close(); PULSE.src = null; }

/* Start it. `refresh(here, only)` redraws what may have changed; `here` says the workspace on screen is concerned,
   `only` the threads that changed in it when nothing else did (null when anything may have). */
function pulseStart(refresh) {
  PULSE.refresh = refresh;
  /* A page out of sight listens to nothing (a browser allows few connections to one server); back in sight, it catches up. */
  document.addEventListener('visibilitychange', () => { if (document.hidden) pulseClose(); else { pulseOpen(); pulseAsk(); } });
  setInterval(() => {
    if (document.hidden) return;
    const live = PULSE.src && PULSE.src.readyState === EventSource.OPEN;
    if (!live) pulseOpen();
    if (Date.now() - PULSE.full >= (live ? PULSE.safety : PULSE.old)) pulseAsk();
  }, PULSE.old);
  pulseOpen();
}
