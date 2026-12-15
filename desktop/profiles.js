/* Which profile a workspace's browser shows: Swim's own (the sign-ins made in the pane), or one of the owner's browser
   profiles synced and ticked for it in Access (swim/cookiesync.py, cookies.js). Each pair (workspace, profile) has a
   partition of its own, so two Google accounts never share a cookie jar: switching shows another jar, it never empties one.

     persist:browser                 Zero, Swim's own
     persist:browser-<wid>           a workspace, Swim's own
     persist:browser-<wid>.<pid>     a workspace, with the cookies of the synced profile <pid>

   The choice is the owner's, from the chip in the browser's bar (web/browserprofile.js), or an agent's (`profile` on the
   pilot's open), kept per workspace in the app's data (`browserprofiles.json`). With none made, a workspace that ticks
   profiles shows the first one; one unticked since falls back the same way. '' is Swim's own. */
'use strict';
const fs = require('fs');
const path = require('path');

const OWN = '';
const clean = (s) => String(s || '').replace(/[^\w-]/g, '');

/* The partition of a workspace with a profile ('' its own). Pure, tested. */
function partition(wid, pid = OWN) {
  const base = !wid || wid === 'zero' ? 'persist:browser' : 'persist:browser-' + clean(wid);
  return pid ? `${base}.${clean(pid)}` : base;
}

/* The profile a workspace shows: its choice while it is still offered, else the first offered, else its own.
   `offered` is the ids ticked for it, or null when not known yet (the plan not read): the choice is then trusted. Pure. */
function pick(choice, offered) {
  if (choice === OWN) return OWN;
  if (!offered) return choice || OWN;
  if (choice && offered.includes(choice)) return choice;
  return offered[0] || OWN;
}

let chosen = {}, file = '';
function load(dir) {
  file = path.join(dir, 'browserprofiles.json');
  try { chosen = JSON.parse(fs.readFileSync(file, 'utf8')) || {}; } catch { chosen = {}; }
}
const choiceOf = (wid) => (Object.prototype.hasOwnProperty.call(chosen, wid) ? chosen[wid] : undefined);
function choose(wid, pid) {
  chosen[wid] = pid || OWN;
  try { fs.writeFileSync(file, JSON.stringify(chosen, null, 2)); } catch { /* kept for this run */ }
}

module.exports = { OWN, partition, pick, load, choiceOf, choose };
