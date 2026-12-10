'use strict';

/* ----------------------------------------------------------------- browsers synced
   A section of Access (access.js): profiles of the owner's own browsers whose cookies go to the browser of each
   workspace ticked (cookiesync.py on the server, desktop/cookies.js on the computer that reads them). One line per
   profile synced, ticked like an account; below, the browsers found on this computer: pick one, then one of its
   profiles, and Sync. Only the desktop app can read a browser: elsewhere the lines show and the picker says so. */

let BROWSERS_HERE = null;   /* the desktop app's answer, asked once per page */
const browserLabel = (p) => `${p.browser} · ${p.name}${p.account ? ` (${p.account})` : ''}`;

function browsersState(p) {
  if (p.error) return `<span style="color:var(--adv)">${esc(p.error)}</span>`;
  if (!p.synced) return 'not synced yet: the desktop app reads it';
  return `synced ${when(p.synced, true)} · ${p.count} cookie${p.count === 1 ? '' : 's'}`;
}

function browsersSection(w, zero, spaces) {
  const list = (S.settings.browsers || []);
  const rows = accessGrid(spaces, list.map((p) => accessRow('browser', [p.id], spaces,
    `${appIcon(p.browser.toLowerCase(), p.browser)}<b>${esc(p.browser)}</b><span class="mu">${esc([p.name, p.account].filter(Boolean).join(' · '))}</span>`,
    `<span class="mu">${browsersState(p)}</span>${DESK && DESK.cookies ? `<button class="fix" data-bsync="${esc(p.id)}">Sync now</button>` : ''}${zero ? `<button class="fix adv" data-brm="${esc(p.id)}">Remove</button>` : ''}`)).join(''));
  return `<section class="stack" id="browsers"><h2>Browsers</h2>
    <div>${rows || none('No browser synced yet.')}</div>
    <form class="inline" id="addbrowser">${DESK && DESK.cookies ? '<span class="mu">Looking for your browsers…</span>' : '<span class="mu">Reading a browser needs the desktop app: open Swim with <code>swim app</code>.</span>'}</form>
    <div class="note">Your own browsers lend their sign-ins: pick a browser and one of its profiles, then Sync. The desktop app reads that profile's cookies on this computer and puts them in the browser of each workspace ticked${zero ? '' : ', here this one'}, so a site you are signed in to there is signed in to in Swim, for you and for an agent acting in the browser. A new one is ticked where you add it. The cookies never go to the server. Swim reads them again every hour and puts only what changed in your browser since. Unticked, a workspace loses the cookies that were put there. On a Mac, the first sync of a Chromium browser asks for its key in the Keychain: allow it.</div></section>`;
}

async function bindBrowsers(w, again) {
  const main = $('#main');
  const syncNow = (id) => guard(async () => { await DESK.cookies.sync(id); await again(); });
  main.querySelectorAll('[data-bsync]').forEach((b) => { b.onclick = () => { b.disabled = true; b.textContent = 'Syncing…'; syncNow(b.dataset.bsync); }; });
  main.querySelectorAll('[data-brm]').forEach((b) => { b.onclick = () => guard(async () => {
    if (!confirm('Stop syncing this profile? Every workspace loses the cookies Swim put there from it.')) return;
    await api(`/browsers/${encodeURIComponent(b.dataset.brm)}`, 'DELETE');
    if (DESK && DESK.cookies) await DESK.cookies.sync();   /* the cookies it put are taken back out now */
    await again();
  }); });
  const form = $('#addbrowser');
  if (!form || !DESK || !DESK.cookies) return;
  BROWSERS_HERE = BROWSERS_HERE || await DESK.cookies.browsers().catch(() => []);
  const found = BROWSERS_HERE.filter((b) => b.profiles.length);
  if (!found.length) { form.innerHTML = '<span class="mu">No browser on this computer whose cookies Swim can read (Chrome, Edge, Brave, Vivaldi, Chromium, Firefox, Zen).</span>'; return; }
  form.innerHTML = `<select class="field" name="browser" aria-label="Browser" style="width:auto;flex:0 1 180px"><option value="">Browser…</option>${found.map((b) => `<option>${esc(b.name)}</option>`).join('')}</select>
    <select class="field" name="profile" aria-label="Profile" style="flex-grow:2" disabled><option value="">Profile…</option></select><button class="pill" disabled>Sync</button>`;
  const fill = () => {
    const b = found.find((x) => x.name === form.browser.value);
    form.profile.innerHTML = b ? b.profiles.map((p) => `<option value="${esc(p.id)}">${esc(p.name)}${p.account ? ` (${esc(p.account)})` : ''}</option>`).join('') : '<option value="">Profile…</option>';
    form.profile.disabled = !b;
    form.querySelector('button').disabled = !b;
  };
  form.browser.onchange = fill;
  if (found.length === 1) { form.browser.value = found[0].name; fill(); }
  form.onsubmit = (e) => { e.preventDefault(); guard(async () => {
    const b = found.find((x) => x.name === form.browser.value), p = b && b.profiles.find((x) => x.id === form.profile.value);
    if (!p) return;
    const btn = form.querySelector('button'); btn.disabled = true; btn.textContent = 'Syncing…';
    const got = await api('/browsers', 'POST', { browser: b.name, profile: p.id, name: p.name, account: p.account, wid: w.id });
    await again();   /* the line shows, ticked here, before the read (the Keychain may ask first) */
    await DESK.cookies.sync(got.id);
    await again();
  }); };
}
