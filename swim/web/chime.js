'use strict';

/* ------------------------------------------------- chimes
   Two sounds, each read from /api/state after every look (`load` in app.js):
   - approval: an agent starts waiting on the owner's approval, in any workspace (`asked`, the ids waiting). Each rings once.
   - done: an agent ends its turn and waits for more, in the workspace on screen only (`busy`, the threads running).
   The first look rings nothing: what was already so is not news.
   A third, meeting, is rung by rings.js at each of a meeting's reminders. */
const CHIME = { asked: null, busy: {}, sounds: {} };
function chimePlay(name) {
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
