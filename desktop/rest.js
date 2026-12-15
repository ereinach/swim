/* Panes at rest: what the browser does with the pages the owner is not looking at, so a pane per thread (panes.js) does
   not cost a browser's worth of memory and processor each. As browsers do with their tabs:
   - frozen after FREEZE out of view: the page stops running (no timer, no script, no processor) and keeps everything
     as it is; it carries on the moment it is shown or an agent acts in it (main.js `freeze`, `wake`);
   - unloaded after UNLOAD out of view, or sooner when more than MOST are loaded, the one left longest ago first: the
     page is closed and its memory given back; what it was (its history, with each page's scroll and form values, as
     Chromium keeps them) is kept and loaded again when it is next shown (main.js `unload`, `pane`).
   Never a pane that is busy: on screen, in a meeting or floating, playing sound, with its console open, or with an agent
   at work in it. Pure: main.js says what each pane is doing, `plan` says which to freeze and which to unload. */
'use strict';

const FREEZE = 5 * 60 * 1000;    /* out of view this long: frozen */
const UNLOAD = 60 * 60 * 1000;   /* out of view this long: unloaded */
const MOST = 8;                  /* loaded pages kept at most, before the ones left longest ago are unloaded */
const LEAST = 30 * 1000;         /* out of view at least this long before it is unloaded for the count: Chromium has kept its scroll and form values by then */
const DRIVEN = 3 * 60 * 1000;    /* an agent acted in it this lately: it is at work there (the server's HOLD, swim/pilot.py) */

/* `list`: one { place, left, busy, frozen } per loaded pane. `left` is when it left the screen (ms), 0 while it shows.
   Answers { freeze: [place…], unload: [place…] }, the unloads oldest first. */
function plan(list, now, o = {}) {
  const freezeAfter = o.freeze ?? FREEZE, unloadAfter = o.unload ?? UNLOAD, most = o.most ?? MOST, least = o.least ?? LEAST;
  const idle = list.filter((p) => p.left > 0 && !p.busy).sort((a, b) => a.left - b.left);
  const unload = idle.filter((p) => now - p.left >= unloadAfter);
  for (const p of idle) {
    if (list.length - unload.length <= most) break;
    if (!unload.includes(p) && now - p.left >= least) unload.push(p);
  }
  const freeze = idle.filter((p) => !p.frozen && !unload.includes(p) && now - p.left >= freezeAfter);
  return { freeze: freeze.map((p) => p.place), unload: unload.map((p) => p.place) };
}

/* What is kept of an unloaded pane: its history up to `keep` entries around where it was, and where it was in them. */
function remember(entries, index, keep = 20) {
  if (!Array.isArray(entries) || !entries.length) return null;
  index = Math.max(0, Math.min(entries.length - 1, Number.isInteger(index) ? index : entries.length - 1));
  const from = Math.max(0, Math.min(index - Math.floor(keep / 2), entries.length - keep));
  const kept = entries.slice(from, from + keep);
  return { entries: kept, index: index - from, url: entries[index].url || '' };
}

module.exports = { FREEZE, UNLOAD, MOST, LEAST, DRIVEN, plan, remember };
