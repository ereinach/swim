'use strict';

/* ------------------------------------------------- chimes
   Two sounds, each read from /api/state after every look (`load` in app.js):
   - approval: an agent starts waiting on the owner's approval, in any workspace (`asked`, the ids waiting). Each rings once.
   - done: an agent ends its turn and waits for more, in the workspace on screen only (`busy`, the threads running).
   The first look rings nothing: what was already so is not news.
   A third, meeting, is rung by rings.js at each of a meeting's reminders. */
const CHIME = { asked: null, busy: {}, sounds: {} };
function chimePlay(name) {
  if (muted()) return;
  const a = CHIME.sounds[name] = CHIME.sounds[name] || new Audio(`/sounds/${name}.mp3`);
  a.currentTime = 0;
  a.play().catch(() => {});   /* a browser that has not been clicked in yet may refuse: then it stays silent */
}
function chime() {
  const all = S.workspaces || [];
  const asked = new Set(all.flatMap((w) => w.asked || []));
  const fresh = CHIME.asked && [...asked].some((id) => !CHIME.asked.has(id));
  CHIME.asked = asked;
  let done = false;
  for (const w of all) {
    const busy = new Set(w.busy || []), before = CHIME.busy[w.id];
    if (before && w.id === S.route?.wid && [...before].some((id) => !busy.has(id))) done = true;
    CHIME.busy[w.id] = busy;
  }
  if (fresh) chimePlay('approval');
  else if (done) chimePlay('done');
}

/* ------------------------------------------------- mute
   One switch for every sound Swim makes by itself: the chimes above, the guardian's spoken nudges (day.js) and the
   sound of its notifications (calendar.js, h2h.js; rings.js is always silent). Kept in this browser (`muted`), so every
   window of it follows. What the owner starts themselves (a voice session, a page in the projector's browser) is not muted.
   In the desktop window on a Mac it sits beside the three window buttons; elsewhere, at the bottom of the rail above
   Settings (`muteRail`, drawn by core.js). */
const MUTE_SVG = (off) => `<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/>${off
  ? '<path d="M16 9.5l5 5M21 9.5l-5 5"/>'
  : '<path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11"/>'}</svg>`;
const muted = () => localStorage.getItem('muted') === '1';
const muteLabel = () => muted() ? 'Sounds off · click to turn them on' : 'Sounds on · click to mute Swim';
function muteToggle() {
  localStorage.setItem('muted', muted() ? '0' : '1');
  if (muted() && 'speechSynthesis' in window) speechSynthesis.cancel();
  muteDraw();
}
function muteDraw() {
  for (const b of document.querySelectorAll('[data-mute]')) {
    b.classList.toggle('muted', muted());
    b.setAttribute('aria-pressed', String(muted()));
    b.setAttribute('aria-label', muteLabel());
    b.title = muteLabel();
    const chip = b.querySelector('.chip') || b;
    chip.innerHTML = MUTE_SVG(muted());
  }
}
/* The rail's button, under the workspaces; none when the window's bar holds it. */
const muteRail = () => document.documentElement.classList.contains('desk') ? ''
  : `<button class="ws mute" data-mute aria-pressed="${muted()}" aria-label="${muteLabel()}"><span class="chip">${MUTE_SVG(muted())}</span><span class="label">${muted() ? 'Sounds off' : 'Sounds on'}</span></button>`;
if (document.documentElement.classList.contains('desk')) {
  const b = document.createElement('button');
  b.id = 'mute'; b.dataset.mute = '';
  document.body.appendChild(b);
  muteDraw();
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-mute]');
  if (!b) return;
  muteToggle();
  const label = b.querySelector('.label');
  if (label) label.textContent = muted() ? 'Sounds off' : 'Sounds on';
});
window.addEventListener('storage', (e) => { if (e.key === 'muted') muteDraw(); });
