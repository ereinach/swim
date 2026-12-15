'use strict';

/* ---------------------------------------------------------------- windows
   In the desktop app, Swim may have several windows that talk to each other (desktop/windows.js): `main` (this page,
   as always), `projector` (the projector alone: it follows the main window's page and shows what it is sent) and
   `day` (the owner's day). They share the server and the pulse, so their data agree already; what passes between them
   here is what the owner does in one that shows in another:
   - the main window tells the projector's where it is (`hash`), and what to show (`project`, `browse`: projector.js);
   - the projector's window sends an annotation to the main window, which goes to the thread of the page annotated and
     puts it in that composer (`annotate`, `hash`);
   - the main window, loaded (a reload: new code), has the projector's window load again too (`reload`), so both run the
     same web app;
   - a link in the day's window opens in the main window (`go`).
   A role's class is on <html> (`role-projector`, `role-day`) for its styles (base.css). */
const WIN_API = (DESK && DESK.windows) || null;
document.documentElement.classList.add('role-' + PROJ_ROLE);

/* The day's page, until it is built: a window of a layout may already ask for it. */
function soonPage() {
  $('#main').innerHTML = `<div class="page gap"><header class="stack"><h1>My day</h1>
    <div class="mu">This window will show your day: the tasks for today, the meetings and what waits on you. Its page is not in this Swim yet.</div></header></div>`;
}

/* Wait until this page shows that place (render, app.js, sets S.shown at its end). */
async function winFollow(hash) {
  if ((location.hash || '') === (hash || '')) return;
  location.hash = hash;
  for (let i = 0; i < 80 && S.shown !== location.hash; i++) await new Promise((ok) => setTimeout(ok, 50));
}

if (WIN_API) {
  /* The main window: each page it goes to, the projector's window goes to as well. */
  /* The main window: arriving at a place whose projector is exposed, the exposed window goes there too. A place that is not exposed leaves it as it was. */
  if (PROJ_ROLE === 'main') window.addEventListener('hashchange', () => { if (DESK.windows.has('projector') && projExposed(placeOfHash(location.hash))) projSend({}); });
  /* The main window loaded (opened, or reloaded for new code): the projector's window loads again with it. */
  if (PROJ_ROLE === 'main' && WIN_API.has('projector')) WIN_API.send('projector', { reload: true });
  /* The day's window keeps its own pages; any other opens in the main window, brought forward. */
  if (PROJ_ROLE === 'day') window.addEventListener('hashchange', (e) => {
    if (!WIN_API.home || location.hash.startsWith(WIN_API.home)) return;
    e.stopImmediatePropagation();   /* registered before app.js's: the router does not draw it here */
    WIN_API.send('main', { go: location.hash, focus: true });
    history.replaceState(null, '', e.oldURL);
  });
  WIN_API.onMessage(async (m) => {
    if (PROJ_ROLE === 'projector') {
      if (typeof m.hash === 'string') {
        const same = (location.hash || '') === m.hash;
        await winFollow(m.hash);
        if (same && S.route) { PS.place = null; projArrive(); projector(); }   /* already there: lands again, the place was exposed now */
      }
      if (m.reload && !(typeof AN === 'object' && AN.on)) { location.reload(); return; }
      if (m.project) { const p = projFind(shownThread(), m.project); if (p) openProjection(p, !!m.auto); }
      else if (m.tab) newTab();
      else if (typeof m.browse === 'string') openBrowser(m.browse || undefined, !!m.auto, typeof m.btab === 'string' ? m.btab : undefined);
      if (m.option) annotateOption(m.option);   /* Option held in the main window (annotate.js) */
    }
    if (PROJ_ROLE === 'main') {
      if (m.back) { PS.place = null; projArrive(); projector(); }
      if (typeof m.go === 'string' && /^#\//.test(m.go)) go(m.go);
      if (Array.isArray(m.annotate) && m.annotate.length === 2) {   /* to the thread the annotated page belongs to: there first */
        if (typeof m.hash === 'string' && /^#\//.test(m.hash) && placeOfHash(m.hash) !== placeOfHash(location.hash)) await winFollow(m.hash);
        annotateAttach(m.annotate[0], m.annotate[1]);
      }
    }
  });
  /* The projector's window opened: the main window puts its own away. Closed: the projector comes back as this place left it. */
  WIN_API.onRoles(() => {
    if (PROJ_ROLE !== 'main' || !S.route) return;
    if (projAway()) { if (B.open) projAside(); projSend({}); }
    else { PS.place = null; projArrive(); projector(); }
  });
  /* The owner closed the exposed window: nothing stays exposed, every projector is back in the main window. */
  if (DESK.windows.onDismissed) DESK.windows.onDismissed(() => {
    if (PROJ_ROLE !== 'main') return;
    localStorage.removeItem('projexposed');
    PS.place = null; projArrive(); projector();
  });
  /* A screen plugged in again: what was exposed there goes back to it. */
  if (PROJ_ROLE === 'main') DESK.screens.onChange(() => setTimeout(() => { if (S.route) { PS.place = null; projArrive(); projector(); } }, 2000));
}
