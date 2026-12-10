/* Shared sign-ins: the sites whose sign-in a workspace lets the server's own browser use (swim/signins.py), kept in
   step between that workspace's profile here and the server. The owner shares a site with the lock in the browser's
   bar (web/lock.js); the server says which sites are shared (GET /api/signins/plan), this file does the rest.

   A sign-in is the site's cookies and what its pages keep in their storage (localStorage, read as its pages load).
   - What changed here goes to the server: at each look (every minute), a moment after a cookie of a shared site
     changes, and when the owner clicks Sync now.
   - What the server's browser changed while the window was closed comes back here at the next look: its cookies
     are put in the profile, its storage in the page when the pane next loads that site.
   - When both changed, this computer wins: the owner signed in here, on their own device.
   Only the shared sites, only their own workspace's profile. Nothing is removed here: stopping a share forgets the
   server's copy and leaves this computer's sign-in alone. */
'use strict';
const fs = require('fs');
const path = require('path');

const LOOK = 60 * 1000;     /* between two looks */
const SOON = 3 * 1000;      /* after a cookie of a shared site changed */
const MOST = 400;           /* storage items read from one page, at most */
const HEAVY = 200 * 1000;   /* characters of storage kept for one page, at most */

/* ------------------------------------------------------------------ pure, tested */

const within = (host, site) => { host = String(host || '').toLowerCase().replace(/^\./, ''); return host === site || host.endsWith('.' + site); };
const SAME = { strict: 'Strict', lax: 'Lax', no_restriction: 'None' };
const SITE = { Strict: 'strict', Lax: 'lax', None: 'no_restriction' };
/* A cookie as the profile holds it (Electron's) -> as it is shared (Playwright's storage state). */
const toShared = (c) => ({ name: c.name, value: c.value, domain: c.domain, path: c.path || '/',
  expires: c.session || !c.expirationDate ? -1 : c.expirationDate, httpOnly: !!c.httpOnly, secure: !!c.secure,
  sameSite: SAME[c.sameSite] || 'Lax' });
/* And back: what `cookies.set` takes. A cookie for one host only has no leading dot, and is set without a domain. */
const toProfile = (c) => {
  const host = String(c.domain || '').replace(/^\./, ''), wide = String(c.domain || '').startsWith('.');
  const out = { url: `http${c.secure ? 's' : ''}://${host}${c.path || '/'}`, name: c.name, value: c.value, path: c.path || '/',
    secure: !!c.secure, httpOnly: !!c.httpOnly, sameSite: SITE[c.sameSite] || 'lax' };
  if (wide) out.domain = c.domain;
  if (c.expires && c.expires > 0) out.expirationDate = c.expires;
  if (out.sameSite === 'no_restriction' && !out.secure) out.sameSite = 'lax';   /* refused otherwise */
  return out;
};
/* What tells one sign-in from another: each cookie's place and value, and the storage. Not the end dates. */
const mark = (cookies, origins) => JSON.stringify([
  cookies.map((c) => `${c.domain}|${c.path}|${c.name}=${c.value}`).sort(),
  origins.map((o) => [o.origin, o.localStorage.map((i) => `${i.name}=${i.value}`).sort()]).sort((a, b) => (a[0] < b[0] ? -1 : 1)),
]);
/* What to do with one shared site, from what the server says (`at`: rev, by) and what was kept at the last look
   (`was`: rev, mark; none the first time): 'push' what this computer has, 'pull' what the server's browser changed,
   or 'rest'. This computer wins when both changed. */
function decide(at, was, now) {
  if (!was) return 'push';
  if (now !== was.mark) return 'push';
  if (at.rev > was.rev) return at.by === 'server' ? 'pull' : 'push';
  return 'rest';
}

/* ------------------------------------------------------------------ the profile and the server */

let home = '', profile = null, token = '', plan = {}, busy = null, soon = null;
let kept = {};   /* per "wid/site": the rev last in step and the mark of what this computer then had */
const panes = new Map();     /* wid -> the pane's webContents */
const stores = new Map();    /* wid -> Map(origin -> [{ name, value }]): storage read as pages loaded */
const pending = new Map();   /* wid -> Map(origin -> [{ name, value }]): the server's, to put in the page when it loads */
const heard = new Set();     /* the profiles whose cookies are listened to */
const electron = () => require('electron');
const file = () => path.join(electron().app.getPath('userData'), 'signins.json');
const keep = () => { try { fs.writeFileSync(file(), JSON.stringify(kept, null, 2)); } catch { /* kept at the next change */ } };
const of = (map, wid) => { if (!map.has(wid)) map.set(wid, new Map()); return map.get(wid); };
const ses = (wid) => electron().session.fromPartition(profile(wid));
const siteOf = (wid, host) => Object.keys(plan[wid] || {}).find((s) => within(host, s)) || '';

async function call(route, body) {
  const auth = token ? { Authorization: 'Bearer ' + token } : {};
  const r = await fetch(home + route, body === undefined ? { headers: auth } : {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Swim': '1', ...auth }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(`${route}: ${r.status}`);
  return r.json();
}

async function cookiesOf(wid, site) {
  const all = await ses(wid).cookies.get({ domain: site });
  return all.filter((c) => within(c.domain, site)).map(toShared);
}
const storageOf = (wid, site) => [...of(stores, wid)].filter(([origin]) => { try { return within(new URL(origin).hostname, site); } catch { return false; } })
  .map(([origin, localStorage]) => ({ origin, localStorage }));

/* In the page: its storage, as a list. Sent as text. */
function dump(most, heavy) {
  const out = []; let size = 0;
  try {
    for (let i = 0; i < localStorage.length && out.length < most; i++) {
      const name = localStorage.key(i), value = localStorage.getItem(name);
      size += name.length + String(value).length;
      if (size > heavy) break;
      out.push({ name, value: String(value) });
    }
  } catch { /* a page that may not read its storage has none to share */ }
  return out;
}
/* In the page: put these items in its storage. Answers whether one of them was new. */
function fill(items) {
  let fresh = false;
  try { for (const i of items) if (localStorage.getItem(i.name) !== i.value) { localStorage.setItem(i.name, i.value); fresh = true; } } catch { /* as above */ }
  return fresh;
}

/* The pane's page, when it is on a shared site: the server's storage is put in it, then its own is read. */
async function read(wid) {
  const wc = panes.get(wid);
  if (!wc || wc.isDestroyed()) return;
  let origin = '', host = '';
  try { const u = new URL(wc.getURL()); if (!/^https?:$/.test(u.protocol)) return; origin = u.origin; host = u.hostname; } catch { return; }
  if (!siteOf(wid, host)) return;
  const waiting = of(pending, wid).get(origin);
  if (waiting) {
    of(pending, wid).delete(origin);
    const fresh = await wc.executeJavaScript(`(${fill})(${JSON.stringify(waiting)})`).catch(() => false);
    if (fresh) { wc.reload(); return; }   /* the page starts again with the sign-in it was given; read then */
  }
  const items = await wc.executeJavaScript(`(${dump})(${MOST}, ${HEAVY})`).catch(() => null);
  if (items) of(stores, wid).set(origin, items);
}

/* A workspace's pane, as it is made (main.js): its storage is read as its pages load. */
function watch(wid, wc) {
  panes.set(wid, wc);
  wc.on('did-finish-load', () => { read(wid).catch(() => {}); });
}

async function step(wid, site, at) {
  const key = `${wid}/${site}`;
  await read(wid);
  const cookies = await cookiesOf(wid, site), origins = storageOf(wid, site);
  const now = mark(cookies, origins), what = decide(at, kept[key], now);
  if (what === 'pull') {
    const got = await call(`/api/ws/${encodeURIComponent(wid)}/signins/${encodeURIComponent(site)}/state`);
    for (const c of got.cookies || []) if (within(c.domain, site)) await ses(wid).cookies.set(toProfile(c)).catch(() => {});
    for (const o of got.origins || []) { of(pending, wid).set(o.origin, o.localStorage); of(stores, wid).set(o.origin, o.localStorage); }
    kept[key] = { rev: got.rev, mark: mark(await cookiesOf(wid, site), storageOf(wid, site)) };
    keep();
    read(wid).catch(() => {});   /* a page of that site on screen takes its storage now */
  } else if (what === 'push') {
    const got = await call(`/api/ws/${encodeURIComponent(wid)}/signins/${encodeURIComponent(site)}/state`,
      { cookies, origins, agent: ses(wid).getUserAgent() });
    kept[key] = { rev: got.rev, mark: now };
    keep();
  }
}

/* One look: every shared site of every workspace, one after the other. Never two looks at once. */
function look() {
  if (busy) return busy;
  busy = (async () => {
    try {
      plan = (await call('/api/signins/plan')).plan || {};
      for (const [wid, sites] of Object.entries(plan)) {
        listen(wid);
        for (const [site, at] of Object.entries(sites)) await step(wid, site, at).catch((err) => console.error(`signins: ${wid} ${site}: ${err.message}`));
      }
      const shared = new Set(Object.entries(plan).flatMap(([wid, sites]) => Object.keys(sites).map((s) => `${wid}/${s}`)));
      const gone = Object.keys(kept).filter((k) => !shared.has(k));
      if (gone.length) { for (const k of gone) delete kept[k]; keep(); }
      return true;
    } catch { return false; }   /* the server is away, or an older one that shares nothing */
    finally { busy = null; }
  })();
  return busy;
}

/* A cookie of a shared site changed (the owner signed in): sent a moment later, not at the next look. */
function listen(wid) {
  const name = profile(wid);
  if (heard.has(name)) return;
  heard.add(name);
  ses(wid).cookies.on('changed', (e, cookie) => {
    if (!siteOf(wid, cookie.domain) || soon) return;
    soon = setTimeout(() => { soon = null; look(); }, SOON);
  });
}

function start(opts) {
  ({ home, profile, token } = opts);
  try { kept = JSON.parse(fs.readFileSync(file(), 'utf8')) || {}; } catch { kept = {}; }
  look();
  setInterval(look, LOOK);
}

module.exports = { start, watch, sync: look, within, toShared, toProfile, mark, decide };
