/* The catalog (catalog.py): the MCP servers an agent can reach, added in a click from Settings.
   A service has routes: a remote MCP server, or a local one this computer runs. Adding one makes a connection,
   asking first for the keys it still needs. Shown as logo buttons under Connections. Accounts (Gmail, Calendar, Drive…) are connected through Composio, under Apps.
   Loaded before app.js, whose helpers ($, esc, api, guard) it uses. */
'use strict';

const CAT = { route: {}, open: null };
const GOOGLE = { data: null, error: '' };  /* the owner's Google Cloud project: which APIs are enabled (googleapis.py) */  /* the route picked for each service, by id */
/* Swim's own Google sign-in (the Cloud project strip and the Gmail, Calendar, Drive and Analytics servers) is hidden:
   accounts are connected through Composio, under Apps. True shows it again. */
const NATIVE_GOOGLE = false;
const VIA = { remote: 'Remote server', local: 'Runs on this computer' };

function catalogRow(s, conns) {
  const i = CAT.route[s.id] || 0, r = s.routes[i];
  const pick = s.routes.length > 1
    ? `<select class="field fix" data-catroute="${esc(s.id)}" aria-label="How to reach ${esc(s.name)}" style="width:auto">${s.routes.map((x, n) => `<option value="${n}" ${n === i ? 'selected' : ''}>${VIA[x.via]}</option>`).join('')}</select>`
    : `<span class="mu fix">${VIA[r.via]}</span>`;
  const added = conns.some((c) => c.service === s.id);
  const notes = [r.note ? esc(r.note) : '', r.missing.length ? `Not found on this computer: <code>${r.missing.map(esc).join('</code>, <code>')}</code>.` : '',
    r.docs ? `<a href="${esc(r.docs)}" target="_blank" rel="noopener">How it works</a>` : ''].filter(Boolean).join(' ');
  return `<form class="catalog" data-catadd="${esc(s.id)}">
      <div class="line"><span class="on">${esc(s.name)}</span><span class="mu" style="flex-grow:2">${esc(s.about)}${added ? ' · added' : ''}</span>${pick}<button class="pill fix">${added ? 'Add again' : 'Add'}</button></div>
      ${r.need.length ? `<div class="inline">${r.need.map((k) => `<input class="field" name="${esc(k)}" type="password" placeholder="${esc(k)}" aria-label="${esc(k)}" autocomplete="off" required>`).join('')}</div>` : ''}
      ${notes ? `<div class="note">${notes}</div>` : ''}</form>`;
}

/* Google's strip above the buttons: sign in once to read which APIs the project has enabled. */
function googleStrip() {
  const d = GOOGLE.data;
  if (!NATIVE_GOOGLE || !d || !d.client) return '';
  const err = GOOGLE.error ? `<div class="note" style="color:var(--adv)">${esc(GOOGLE.error)}</div>` : '';
  if (!d.connected) return `<div class="line"><span class="on">Your Google Cloud project</span><span class="mu" style="flex-grow:2">Sign in once, read only, to see which APIs it has enabled.</span><button class="pill fix" data-gconnect>Connect</button></div>${err}`;
  const other = d.other.length ? `<details class="note"><summary>${d.other.length} other enabled API${d.other.length > 1 ? 's' : ''} with no integration yet</summary>${d.other.map((x) => `<code>${esc(x.name)}</code>`).join(' ')}</details>` : '';
  return `<div class="line"><span class="on">Your Google Cloud project</span><span class="mu" style="flex-grow:2">${d.enabled.length} APIs enabled in project ${esc(d.project)}${d.read ? ' · read ' + when(d.read, true) : ''}</span><button class="fix" data-grefresh>Refresh</button><button class="fix adv" data-gdisconnect>Disconnect</button></div>${err}${other}`;
}
/* The catalog's servers as logo buttons, under Connections: a click opens that service's form (route, keys, Add) under the grid. */
function catalogGrid(g) {
  const list = g.catalog.filter((s) => NATIVE_GOOGLE || !s.google_api);
  const open = list.find((s) => s.id === CAT.open), state = (NATIVE_GOOGLE && GOOGLE.data && GOOGLE.data.connected && GOOGLE.data.entries) || {};
  return `${googleStrip()}<div class="appgrid">${list.map((s) => `<button type="button" class="appbtn${s.id === CAT.open ? ' on' : ''}${state[s.id] === 'off' ? ' off' : ''}" data-catopen="${esc(s.id)}" title="${esc(state[s.id] === 'off' ? s.name + ': its API is not enabled in your Google Cloud project' : s.about)}">${appIcon(s.icon || s.id, s.name)}<span>${esc(s.name)}</span>${state[s.id] === 'off' ? '<small class="mu">API off</small>' : ''}</button>`).join('')}</div>
    ${open ? `<div class="catalog-open">${state[open.id] === 'off' ? `<div class="note">The API for ${esc(open.name)} is not enabled in your project. <a href="https://console.cloud.google.com/apis/library/${esc(open.google_api)}?project=${esc(GOOGLE.data.project)}" target="_blank" rel="noopener">Enable it</a>, then press Refresh.</div>` : ''}${catalogRow(open, g.connections)}</div>` : ''}`;
}
async function googleLoad(redraw) {
  try { GOOGLE.data = await api('/google'); } catch (e) { GOOGLE.data = null; return; }
  redraw();
}

function bindCatalog(again, redraw) {
  if (NATIVE_GOOGLE && !GOOGLE.data) googleLoad(redraw);
  const gdo = (fn) => guard(async () => { GOOGLE.error = ''; try { GOOGLE.data = await fn(); } catch (e) { GOOGLE.error = String(e.message || e); } redraw(); });
  const gc = $('#main').querySelector('[data-gconnect]');
  if (gc) gc.onclick = () => guard(async () => {
    const { url } = await api('/google/connect', 'POST'); window.open(url, '_blank', 'noopener');
    for (let i = 0; i < 60 && !(GOOGLE.data && GOOGLE.data.connected); i++) { await new Promise((r) => setTimeout(r, 2000)); GOOGLE.data = await api('/google'); }
    redraw();
  });
  const gr = $('#main').querySelector('[data-grefresh]'); if (gr) gr.onclick = () => gdo(() => api('/google/refresh', 'POST'));
  const gd = $('#main').querySelector('[data-gdisconnect]'); if (gd) gd.onclick = () => gdo(() => api('/google', 'DELETE'));
  $('#main').querySelectorAll('[data-catopen]').forEach((b) => { b.onclick = () => { CAT.open = CAT.open === b.dataset.catopen ? null : b.dataset.catopen; redraw(); }; });
  $('#main').querySelectorAll('[data-catroute]').forEach((sel) => { sel.onchange = () => { CAT.route[sel.dataset.catroute] = Number(sel.value); redraw(); }; });
  $('#main').querySelectorAll('[data-catadd]').forEach((f) => { f.onsubmit = (e) => { e.preventDefault(); guard(async () => {
    const keys = Object.fromEntries([...f.querySelectorAll('input[type=password]')].map((x) => [x.name, x.value]));
    await api(`/catalog/${f.dataset.catadd}`, 'POST', { route: CAT.route[f.dataset.catadd] || 0, keys });
    await again();
  }); }; });
}
