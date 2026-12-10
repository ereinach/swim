'use strict';

/* ---------------------------------------------------------------- screens
   Settings → Screens: the layouts of screens this computer keeps (desktop/windows.js, desktop/layouts.js). One line
   per set of screens: its name, its screens, and where each of Swim's windows goes. Only the one plugged in now is
   edited: the owner puts the windows where they want them, then keeps their places. The others are renamed or
   removed. Kept by the desktop app on this machine ($SWIM_HOME/screens.json): nothing here goes to the server. */
const SCR = { data: null };
const SCR_API = () => (window.swimDesktop && window.swimDesktop.screens) || null;

function screensTab() {
  if (!SCR_API()) return `<section class="stack"><h2>Screens</h2><div class="note">Only in the desktop app: it is what opens Swim's windows and puts them on your screens. Each computer keeps its own layouts.</div></section>`;
  return `<section class="stack" id="screens"><div class="mu">Reading the screens…</div></section>`;
}
/* A screen as the owner knows it: its name when the system gives one, its size, and which side it is on. */
function scrName(s, list) {
  const i = list.findIndex((x) => String(x.id) === String(s.id));
  const side = list.length < 2 ? '' : i === 0 ? 'left' : i === list.length - 1 ? 'right' : 'middle';
  return `${s.label || (side ? `The ${side} screen` : 'The screen')} <span class="mu">${s.width}×${s.height}${s.label && side ? `, ${side}` : ''}</span>`;
}
const scrSorted = (list) => [...list].sort((a, b) => (a.x - b.x) || (a.y - b.y));
/* Where each window goes in a layout, one line each. */
function scrWindows(l, roles) {
  const screens = scrSorted(l.screens);
  const lines = Object.entries(l.windows || {}).map(([role, s]) => {
    const on = screens.find((x) => String(x.id) === String(s.screen));
    return `<li><span class="on">${esc(roles[role] || role)}</span> <span class="mu">on</span> ${on ? scrName(on, screens) : 'a screen not in this layout'}<span class="mu">${s.full ? ', full screen' : `, ${s.width}×${s.height}`}</span></li>`;
  });
  return lines.length ? `<ul class="scrwins">${lines.join('')}</ul>` : '<div class="mu">No window kept.</div>';
}
function screensDraw() {
  const box = $('#screens'), d = SCR.data;
  if (!box || !d) return;
  const now = d.layouts.find((l) => l.id === d.current);
  const toggles = Object.entries(d.roles).filter(([r]) => r !== 'main').map(([r, label]) => d.open.includes(r)
    ? `<button class="outline" data-scrclose="${r}">Close the window “${esc(label)}”</button>`
    : `<button class="outline" data-scropen="${r}">Open the window “${esc(label)}”</button>`).join('');
  const plugged = scrSorted(d.screens).map((s) => `<li>${scrName(s, scrSorted(d.screens))}</li>`).join('');
  const current = `<div class="scrcard on">
      <div class="scrhead">${now ? `<input class="field" data-scrname="${esc(now.id)}" value="${esc(now.name)}" aria-label="Name of this layout">` : '<span class="on">These screens are not kept yet</span>'}<span class="scrnow">Plugged in now</span></div>
      <ul class="scrlist">${plugged}</ul>
      ${now ? scrWindows(now, d.roles) : '<div class="note">Swim shows one window here, with the projector in it. Open the windows you want, put each where it goes (full screen too), then keep their places.</div>'}
      <div class="inline">${toggles}</div>
      <div class="inline"><button class="pill" id="scrsave">Save current positions</button>${now ? '<button class="outline" id="scrapply">Put the windows back</button>' : ''}${now ? `<button class="adv" data-scrrm="${esc(now.id)}">Remove</button>` : ''}</div>
    </div>`;
  const others = d.layouts.filter((l) => l.id !== d.current).map((l) => `<div class="scrcard">
      <div class="scrhead"><input class="field" data-scrname="${esc(l.id)}" value="${esc(l.name)}" aria-label="Name of this layout"><button class="adv fix" data-scrrm="${esc(l.id)}">Remove</button></div>
      <ul class="scrlist">${scrSorted(l.screens).map((s) => `<li>${scrName(s, scrSorted(l.screens))}</li>`).join('')}</ul>
      ${scrWindows(l, d.roles)}
      <div class="note">Plug in these screens to change where the windows go.</div></div>`).join('');
  box.innerHTML = `<h2>Screens</h2>
    <div class="note">For each set of screens you plug in, Swim remembers where its windows go: Swim itself, the projector on its own, and your day. When these screens are plugged in again, at the start or later, the windows go back to their places. Kept on this computer.</div>
    ${window.swimDesktop.windows.expose ? '' : `<div class="note" id="scrold">${esc(EXPOSE_OLD)}</div>`}
    ${current}${others ? `<h2>Other layouts</h2>${others}` : ''}`;
}
async function screensLoad() {
  if (!SCR_API() || !$('#screens')) return;
  SCR.data = await SCR_API().list();
  screensDraw();
}
function screensBind() {
  const api = SCR_API(), box = $('#screens');
  if (!api || !box) return;
  const did = (p) => guard(async () => { const d = await p; if (d) { SCR.data = d; screensDraw(); } });
  box.onclick = (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.id === 'scrsave') return did(api.save());
    if (b.id === 'scrapply') return did(api.apply());
    if (b.dataset.scropen) return did(window.swimDesktop.windows.open(b.dataset.scropen));
    if (b.dataset.scrclose) return did(window.swimDesktop.windows.close(b.dataset.scrclose));
    if (b.dataset.scrrm && confirm('Forget this layout? The windows stay where they are.')) return did(api.remove(b.dataset.scrrm));
  };
  box.onchange = (e) => { const i = e.target.closest('[data-scrname]'); if (i && i.value.trim()) did(api.rename(i.dataset.scrname, i.value)); };
  screensLoad().catch(() => {});
}
/* A screen plugged in or out, a window opened or closed: the tab, when on screen, shows it. */
if (SCR_API()) {
  SCR_API().onChange(() => screensLoad().catch(() => {}));
  window.swimDesktop.windows.onRoles(() => screensLoad().catch(() => {}));
}
