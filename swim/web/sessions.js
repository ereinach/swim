/* Web sessions (sessions.py): apps read through a sign-in in the desktop app's browser, where no API reaches
   (LinkedIn's, X's and Instagram's messages; Facebook for browsing). Zero's are apps like the others: connected in Settings, ticked like any account (access.js). This is the section of a workspace's Preferences for one signed in to there, for it alone. Loaded before core.js, whose helpers ($, esc, api, guard, when) it uses. */
'use strict';

function sessionState(s) {
  if (!s.signed) return 'Not signed in';
  const who = s.me && s.me.name ? `Signed in as ${esc(s.me.name)}` : 'Signed in';
  if (s.reads === false) return `${who}, for browsing`;
  if (!s.on) return `${who}, not read`;
  const read = s.now ? 'reading now' : s.seen ? `read ${when(s.seen, true)}, ${s.conversations} conversation${s.conversations === 1 ? '' : 's'}` : 'not read yet';
  return `${who}, ${read}`;
}

/* A workspace's own sign-in: connected like an app, but for this workspace alone (Zero's are in Settings, ticked under Apps). */
function sessionRow(wid, r) {
  const own = r.own;
  if (!own.on) return `<div class="line"><span class="on">${esc(own.name)}</span><span class="mu" style="flex-grow:3">Only to use an account other than Zero's here</span><button class="fix" data-sesconnect="${esc(own.service)}" data-url="${esc(own.signin)}">Connect for this workspace</button></div>`;
  return `<div class="line"><span class="on">${esc(own.name)}</span><span class="mu" style="flex-grow:3">${sessionState(own)}${own.error ? ` · <span style="color:var(--adv)">${esc(own.error)}</span>` : ''}</span>
    ${DESK ? `<button class="fix" data-signin="${esc(own.signin)}">${own.signed ? 'Open' : 'Sign in'}</button>` : ''}${own.signed && own.reads !== false ? `<button class="fix" data-sesnow="${esc(own.service)}" ${own.now ? 'disabled' : ''}>Read now</button>` : ''}<button class="fix adv" data-sesoff="${esc(own.service)}">Remove</button></div>`;
}

async function sessionsPrefs(wid) {
  const box = $('#wsessions');
  if (!box || wid === 'zero') return;   /* Zero's are apps, connected in Settings and ticked under Apps */
  const got = await api(`/ws/${wid}/sessions`);
  box.hidden = false;
  box.innerHTML = `<h2>Apps of this workspace only</h2><div>${got.services.map((r) => sessionRow(wid, r)).join('')}</div>
    <div class="note">${DESK ? '' : '<b>These need the desktop app</b> (<code>swim app</code>). '}Signed in to in this workspace's own browser, read here and nowhere else. To share an account between workspaces, connect it in Settings and tick it under Apps above.</div>`;
  healthFocus();   /* the line above the page asked for this section (health.js) */
  const again = () => sessionsPrefs(wid);
  box.querySelectorAll('[data-signin]').forEach((b) => { b.onclick = () => openBrowser(b.dataset.signin); });
  box.querySelectorAll('[data-sesconnect]').forEach((b) => { b.onclick = () => guard(async () => {
    if (!DESK) throw new Error('This is read through the desktop app: open Swim with swim app, then click it again.');
    await api(`/ws/${wid}/sessions/${b.dataset.sesconnect}/on`, 'POST', { on: true }); openBrowser(b.dataset.url); await again(); }); });
  box.querySelectorAll('[data-sesoff]').forEach((b) => { b.onclick = () => guard(async () => { await api(`/ws/${wid}/sessions/${b.dataset.sesoff}/on`, 'POST', { on: false }); await again(); }); });
  box.querySelectorAll('[data-sesnow]').forEach((b) => { b.onclick = () => guard(async () => { await api(`/ws/${wid}/sessions/${b.dataset.sesnow}/now`, 'POST'); await again(); }); });
}
