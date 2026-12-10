'use strict';

/* The lock in the browser's bar: share the sign-in of the site on screen with the server's own browser
   (swim/signins.py), so an agent can still act there when this computer is off. It always speaks of the site on screen:

     open, grey           the sign-in stays on this computer; a click offers to share it
     closed, accent       shared, and in step; a click says since when, with Sync now and Stop sharing
     closed, with a dot   the server's browser was asked to sign in: sign in here again
     crossed out          a site that is never shared (LinkedIn), a click says why
     hidden               this Swim has no browser of its own (docs/HOSTING.md), or no site is on screen

   Sharing is the owner's click. Once shared, the desktop app keeps the sign-in in step by itself
   (desktop/signins.js). Preferences → Access lists a workspace's shared sites (`signinsPrefs`), to stop one. */
const LOCK = { wid: '', host: '', at: 0, got: null };
const LOCK_EVERY = 20000;
const LOCK_PIC = {
  open: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="3" y="6.5" width="8" height="5.5" rx="1.4"/><path d="M5 6.5V4.6a2 2 0 0 1 3.9-.7"/></svg>',
  shut: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="3" y="6.5" width="8" height="5.5" rx="1.4"/><path d="M5 6.5V4.6a2 2 0 0 1 4 0v1.9"/></svg>',
  never: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="3" y="6.5" width="8" height="5.5" rx="1.4"/><path d="M5 6.5V4.6a2 2 0 0 1 4 0v1.9M2 2l10 10.5"/></svg>',
};
const lockHost = () => { try { const u = new URL((B.state || {}).url || ''); return /^https?:$/.test(u.protocol) ? u.hostname : ''; } catch { return ''; } };
const lockShared = () => LOCK.got && (LOCK.got.sites || []).find((s) => s.site === LOCK.got.site);
/* What the lock says of the site on screen: its state, and the words under the pointer. */
function lockState() {
  const g = LOCK.got;
  if (!g || !g.can || !g.site) return null;
  if (g.refused) return { pic: 'never', cls: 'never', tip: `${g.site} is never shared with the server` };
  const s = lockShared();
  if (!s) return { pic: 'open', cls: '', tip: `Let the server use your ${g.site} sign-in when this computer is off` };
  if (s.wants) return { pic: 'shut', cls: 'on wants', tip: `${g.site}: the server was asked to sign in. Sign in here again.` };
  return { pic: 'shut', cls: 'on', tip: `${g.site} is shared with the server${s.synced ? '' : ': waiting for its first sync'}` };
}
function lockDraw() {
  const b = $('#browserlock');
  if (!b) return;
  const st = !B.cur && LOCK.host ? lockState() : null;
  b.hidden = !st;
  if (!st) return;
  b.className = st.cls;
  b.innerHTML = LOCK_PIC[st.pic];
  b.title = st.tip;
  b.setAttribute('aria-label', st.tip);
}
/* Called when the browser's page changes (projector.js) and at each refresh: asks the server only when the site
   changed, or after a while. */
async function lockSync(now) {
  if (!DESK || !$('#browserlock')) return;
  const wid = S.route.wid || 'zero', host = lockHost();
  const same = wid === LOCK.wid && host === LOCK.host;
  if (!same) { LOCK.wid = wid; LOCK.host = host; LOCK.got = null; lockDraw(); }
  if (!host || (same && !now && Date.now() - LOCK.at < LOCK_EVERY)) return lockDraw();
  LOCK.at = Date.now();
  try {
    const got = await api(`/ws/${wid}/signins?url=` + encodeURIComponent('https://' + host));
    if (wid === LOCK.wid && host === LOCK.host) LOCK.got = got;
  } catch { /* an older server has no lock: it stays hidden */ }
  lockDraw();
}
/* Have the desktop app send (or take) the sign-ins now, then read the state again. */
async function lockSend() {
  if (DESK.signins) await DESK.signins.sync();
  await lockSync(true);
}
function lockSheet() {
  const g = LOCK.got, s = lockShared(), wid = LOCK.wid;
  if (!g) return;
  const name = (S.workspaces || []).find((w) => w.id === wid);
  const where = wid === 'zero' ? 'Zero' : (name ? name.name : 'this workspace');
  const body = g.refused ? `<p>${esc(g.refused)}</p>`
    : !s ? `<p>When this computer is off, an agent of ${esc(where)} can then still read and act on <b>${esc(g.site)}</b>, in a browser the server runs, signed in as you are here.</p>
        <ul><li>Only this site's sign-in leaves this computer, for ${esc(where)} only.</li>
        <li>It is kept on the server in a file only Swim's user can read. It is not encrypted.</li>
        <li>A click that sends, pays or deletes still waits for your answer in the thread.</li>
        <li>${esc(g.site)} may ask the server for a code the first time: the lock then shows a dot, and you sign in here again.</li></ul>`
      : `${s.wants ? `<p class="lockwarn">${esc(s.wants)} The fresh sign-in is then sent by itself.</p>` : ''}
        <p>The server's browser may use your <b>${esc(g.site)}</b> sign-in in ${esc(where)}, when this computer is off.</p>
        <p class="mu">Shared ${when(s.since, true)} · ${s.synced ? `last in step ${when(s.synced, true)}, from ${s.by === 'server' ? 'the server' : 'this computer'}` : 'not sent yet: sign in on this page, it goes by itself'}</p>`;
  const acts = g.refused ? '' : !s ? '<button type="button" class="pill" data-lock="share">Share with the server</button>'
    : '<button type="button" class="pill" data-lock="sync">Sync now</button><button type="button" class="fix adv" data-lock="stop">Stop sharing</button>';
  let box = $('#lockmodal');
  if (!box) { box = document.createElement('div'); box.id = 'lockmodal'; document.body.appendChild(box); }
  box.innerHTML = `<div class="locksheet" role="dialog" aria-modal="true" aria-labelledby="locktitle">
    <div class="locktop"><h2 id="locktitle">${g.refused ? `${esc(g.site)} stays on this computer` : s ? `${esc(g.site)} is shared with the server` : `Let the server use your ${esc(g.site)} sign-in?`}</h2><button type="button" data-lock="close" aria-label="Close">Close</button></div>
    ${body}<div class="lockacts">${acts}</div></div>`;
  const close = () => { box.remove(); document.removeEventListener('keydown', key); };
  const key = (e) => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', key);
  box.onclick = (e) => {
    const b = e.target.closest('[data-lock]');
    if (e.target === box || (b && b.dataset.lock === 'close')) return close();
    if (!b) return;
    b.disabled = true;
    guard(async () => {
      try {
        if (b.dataset.lock === 'share') await api(`/ws/${wid}/signins`, 'POST', { url: 'https://' + LOCK.host });
        if (b.dataset.lock === 'stop') await api(`/ws/${wid}/signins/${encodeURIComponent(g.site)}`, 'DELETE');
        await lockSend();
      } finally { close(); }
      if (b.dataset.lock !== 'stop') lockSheet();   /* what it came to: shared, and whether it is in step */
    });
  };
}
function lockBind() {
  const b = $('#browserlock');
  if (b) b.onclick = () => guard(async () => { await lockSync(true); lockSheet(); });
}

/* Preferences → Access: the sites this workspace shares with the server's browser, each with Stop sharing. */
async function signinsPrefs(wid) {
  const box = $('#wsignins');
  if (!box) return;
  let got;
  try { got = await api(`/ws/${wid}/signins`); } catch { return; }
  if (!got.can && !got.sites.length) return;   /* no browser on this Swim, and nothing shared: nothing to say */
  box.hidden = false;
  const row = (s) => `<div class="line"><span class="on">${esc(s.site)}</span><span class="mu" style="flex-grow:3">${s.wants ? `<span style="color:var(--adv)">${esc(s.wants)}</span>`
    : s.synced ? `in step ${when(s.synced, true)}, from ${s.by === 'server' ? 'the server' : 'your computer'}` : 'not sent yet: open the site in the desktop app\'s browser'}</span>
    ${DESK ? `<button class="fix" data-siteopen="${esc(s.site)}">Open</button>` : ''}<button class="fix adv" data-sitestop="${esc(s.site)}">Stop sharing</button></div>`;
  box.innerHTML = `<h2>Sign-ins the server may use</h2><div>${got.sites.map(row).join('') || none('None yet.')}</div>
    <div class="note">Sites you signed in to in this workspace's browser and shared with the lock in its bar. When your computer is off, an agent here acts on them in a browser the server runs, signed in as you were. Each sign-in is kept on the server in a file only Swim's user can read, never in git. A click that sends, pays or deletes still waits for you. To share another site, open it in the browser and click the lock.${got.can ? '' : ' <b>This Swim has no browser of its own yet</b>: see docs/HOSTING.md.'}</div>`;
  healthFocus();
  box.querySelectorAll('[data-siteopen]').forEach((b) => { b.onclick = () => openBrowser('https://' + b.dataset.siteopen); });
  box.querySelectorAll('[data-sitestop]').forEach((b) => { b.onclick = () => guard(async () => {
    if (!confirm(`Stop sharing ${b.dataset.sitestop}? Its sign-in is removed from the server. Your computer keeps its own.`)) return;
    await api(`/ws/${wid}/signins/${encodeURIComponent(b.dataset.sitestop)}`, 'DELETE');
    await signinsPrefs(wid);
  }); });
}
