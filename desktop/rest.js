/* Panes at rest: what the browser does with the pages the owner is not looking at, so a pane per thread (panes.js) does
   not cost a browser's worth of memory and processor each. As browsers do with their tabs, a pane is unloaded after
   UNLOAD out of view, or sooner when more than MOST are loaded, the one left longest ago first: the page is closed and its
   memory given back; what it was (its history, with each page's scroll and form values, as Chromium keeps them) is kept
   and loaded again when it is next shown (main.js `unload`, `pane`). Until then a pane out of view is a hidden page, which
   Chromium slows down by itself (its timers throttled, more so after five minutes).
   Never frozen: Chromium's freeze through the debugger (Page.setWebLifecycleState) also marks the page hidden, and its
   "active" does not show it again, so a page frozen once could come back on screen as a still picture that takes no
   click nor wheel (its scripts still running).
   Never a pane that is busy: on screen, in a meeting or floating, playing sound, with its console open, or with an agent
   at work in it. Pure: main.js says what each pane is doing, `plan` says which to unload. */
'use strict';

const UNLOAD = 60 * 60 * 1000;   /* out of view this long: unloaded */
const MOST = 8;                  /* loaded pages kept at most, before the ones left longest ago are unloaded */
const LEAST = 30 * 1000;         /* out of view at least this long before it is unloaded for the count: Chromium has kept its scroll and form values by then */
const DRIVEN = 3 * 60 * 1000;    /* an agent acted in it this lately: it is at work there (the server's HOLD, swim/pilot.py) */

/* `list`: one { place, left, busy } per loaded pane. `left` is when it left the screen (ms), 0 while it shows.
   Answers { unload: [place…] }, oldest first. */
function plan(list, now, o = {}) {
  const unloadAfter = o.unload ?? UNLOAD, most = o.most ?? MOST, least = o.least ?? LEAST;
  const idle = list.filter((p) => p.left > 0 && !p.busy).sort((a, b) => a.left - b.left);
  const unload = idle.filter((p) => now - p.left >= unloadAfter);
  for (const p of idle) {
    if (list.length - unload.length <= most) break;
    if (!unload.includes(p) && now - p.left >= least) unload.push(p);
  }
  return { unload: unload.map((p) => p.place) };
}

/* What is kept of an unloaded pane: its history up to `keep` entries around where it was, and where it was in them. */
function remember(entries, index, keep = 20) {
  if (!Array.isArray(entries) || !entries.length) return null;
  index = Math.max(0, Math.min(entries.length - 1, Number.isInteger(index) ? index : entries.length - 1));
  const from = Math.max(0, Math.min(index - Math.floor(keep / 2), entries.length - keep));
  const kept = entries.slice(from, from + keep);
  return { entries: kept, index: index - from, url: entries[index].url || '' };
}

module.exports = { UNLOAD, MOST, LEAST, DRIVEN, plan, remember };
