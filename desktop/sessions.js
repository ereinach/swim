/* Web sessions: services Swim reads through a sign-in in a workspace's browser, where no API reaches
   (LinkedIn's messages first). The server says what to do (GET /api/sessions/plan, sessions.py); this file
   does it, and hands back what it read. One reader per service, in readers/.

   A waterfall, like the apps. A sign-in made in Zero's browser may be granted to other workspaces: its
   cookies for that service are copied into each granted workspace's profile, and kept in step (a sign-out
   in Zero, or a grant unticked, takes them away). A sign-in made in another workspace stays in its profile.

   A service is read once, in the profile it was signed in to, never through a copy. Read-only, and paced
   like one person: a look every 15 minutes or so while Swim runs, the requests spaced out, and a stop
   when the service pushes back (a limit, a security check, a sign-out), said in Preferences.

   A local reader (`local` on it: WhatsApp, read from its Mac app's own files) has no sign-in and no browser: it is
   read in Zero alone, once the owner switched it on, and granted to others by their ticks, with nothing to copy. */
const { BrowserWindow, app, session } = require('electron');
const fs = require('fs');
const path = require('path');

const SERVICES = ['linkedin', 'whatsapp', 'x', 'instagram', 'facebook'];   /* one reader each, in readers/ */
/* A reader with no `read` (Facebook) is for browsing only: its sign-in is said and shared, nothing is read. */
/* A service's reader, as its file is now: one that changed since it was loaded (a fix merged while Swim runs) is
   loaded again, so it does not wait for the owner to quit and reopen the window. One that no longer loads keeps the last. */
const loaded = {};
function readerOf(service) {
  if (!SERVICES.includes(service)) return null;
  const at = (loaded[service] || {}).at;
  try {
    const src = require.resolve('./readers/' + service), now = fs.statSync(src).mtimeMs;
    if (now !== at) {
      delete require.cache[src];
      loaded[service] = { ...loaded[service], at: now };
      loaded[service].reader = require(src);
    }
  } catch (err) { console.error(`sessions: reader ${service}: ${err.message}`); }
  return (loaded[service] || {}).reader || null;
}
const EVERY = 15 * 60 * 1000;   /* between two reads of a service */
const JITTER = 4 * 60 * 1000;   /* added at random, so the reads do not fall on the minute */
const LOOK = 60 * 1000;         /* how often the plan is asked for */
const BACKOFF = [60, 180, 360, 720].map((m) => m * 60 * 1000);   /* after a push back, longer each time */
const LONGEST = 15 * 60 * 1000;   /* a read still going after this is stopped, so one stuck read does not stop them all */

let home = '', profile = null, token = '';
const file = () => path.join(app.getPath('userData'), 'sessions.json');
/* What is kept between launches: the grants copied, and each reader's own state (where it got to). */
let kept = { copied: {}, readers: {}, next: {}, backoff: {} };
const keep = () => fs.writeFileSync(file(), JSON.stringify(kept, null, 2));

async function call(route, body) {
  const auth = token ? { Authorization: 'Bearer ' + token } : {};   /* a Swim on another machine lets in its owner token */
  const r = await fetch(home + route, body === undefined ? { headers: auth } : {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Swim': '1', ...auth }, body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${route}: ${r.status}`);
  return r.json();
}

/* ------------------------------------------------------------------ grants */

const cookieUrl = (c) => `http${c.secure ? 's' : ''}://${c.domain.replace(/^\./, '')}${c.path || '/'}`;
async function cookiesOf(ses, domains) {
  const all = [];
  for (const d of domains) all.push(...await ses.cookies.get({ domain: d }));
  return [...new Map(all.map((c) => [`${c.domain}|${c.path}|${c.name}`, c])).values()];
}
async function clear(ses, domains) {
  for (const c of await cookiesOf(ses, domains)) await ses.cookies.remove(cookieUrl(c), c.name).catch(() => {});
}
/* Zero's cookies for a service, put in a workspace's profile when they changed since the last copy. */
async function copy(wid, service, domains) {
  const from = session.fromPartition(profile('zero')), to = session.fromPartition(profile(wid));
  const got = await cookiesOf(from, domains);
  const mark = got.map((c) => `${c.domain}|${c.path}|${c.name}=${c.value}`).sort().join('\n');
  const was = (kept.copied[wid] || {})[service];
  if (was === mark) return;
  await clear(to, domains);
  for (const c of got) {
    const { domain, path: p, name, value, secure, httpOnly, expirationDate, sameSite } = c;
    await to.cookies.set({ url: cookieUrl(c), domain, path: p, name, value, secure, httpOnly, expirationDate,
      sameSite: sameSite === 'unspecified' ? undefined : sameSite }).catch(() => {});
  }
  (kept.copied[wid] = kept.copied[wid] || {})[service] = mark;
  keep();
}
async function uncopy(wid, service, domains) {
  await clear(session.fromPartition(profile(wid)), domains);
  delete kept.copied[wid][service];
  keep();
}

/* ------------------------------------------------------------------ reading */

/* A hidden window on the profile, where a reader runs its requests as the service's own page would. */
function worker(wid) {
  const w = new BrowserWindow({ show: false, width: 1280, height: 900,
    webPreferences: { partition: profile(wid), sandbox: true, contextIsolation: true, nodeIntegration: false } });
  w.webContents.setAudioMuted(true);
  return w;
}

const busy = new Set();
async function read(wid, service, reader) {
  const key = `${wid}/${service}`;
  if (busy.has(key)) return;
  busy.add(key);
  const w = reader.local ? null : worker(wid);
  try {
    const state = kept.readers[key] || {};
    let timer;
    const got = await Promise.race([
      reader.read(w.webContents, state, { pause: (ms) => new Promise((ok) => setTimeout(ok, ms + Math.random() * ms)) }),
      new Promise((_, no) => { timer = setTimeout(() => no(new Error('The read took too long and was stopped')), LONGEST); }),
    ]).finally(() => clearTimeout(timer));
    kept.readers[key] = got.state;
    await call(`/api/sessions/${wid}/${service}/push`, { me: got.me, conversations: got.conversations, messages: got.messages });
    const every = reader.every || EVERY;
    kept.next[key] = Date.now() + every + Math.random() * JITTER * every / EVERY;
    delete kept.backoff[key];
  } catch (err) {
    const kind = err.kind || 'error', n = kept.backoff[key] || 0;
    if (err.state) kept.readers[key] = err.state;
    if (kind === 'pushback') kept.backoff[key] = n + 1;
    kept.next[key] = Date.now() + (kind === 'pushback' ? BACKOFF[Math.min(n, BACKOFF.length - 1)] : EVERY);
    if (kind !== 'offline') await call(`/api/sessions/${wid}/${service}/report`, { signed: kind !== 'signedout', error: String(err.message || err).slice(0, 300), pushback: kind === 'pushback' }).catch(() => {});
  } finally {
    keep();
    if (w && !w.isDestroyed()) w.destroy();
    busy.delete(key);
  }
}

/* The replies the owner confirmed, sent one after the other, with a pause between two. */
async function deliver(wid, service, reader, items) {
  const key = `${wid}/${service}`;
  if (busy.has(key)) return;
  busy.add(key);
  const w = reader.local ? null : worker(wid), pause = (ms) => new Promise((ok) => setTimeout(ok, ms + Math.random() * ms));
  try {
    for (const item of items) {
      let ok = true, error = '';
      try { await reader.send(w.webContents, kept.readers[key] || {}, item, { pause }); } catch (err) { ok = false; error = String(err.message || err); }
      await call(`/api/sessions/${wid}/${service}/sent`, { id: item.id, ok, error }).catch(() => {});
      await pause(3000);
    }
  } finally {
    if (w && !w.isDestroyed()) w.destroy();
    busy.delete(key);
  }
}

/* Whether a profile holds a copy of Zero's sign-in rather than one of its own: the reader's cookie is Zero's. */
async function isCopy(wid, ses, name, domains) {
  if (wid === 'zero') return false;
  const value = async (s) => (await cookiesOf(s, domains)).filter((c) => c.name === name).map((c) => c.value).join();
  const mine = await value(ses);
  return !!mine && mine === await value(session.fromPartition(profile('zero')));
}

/* One look at a time: two at once could work from different plans, one copying Zero's sign-in in as the other
   takes it for the workspace's own. A look asked for meanwhile runs once this one ends. */
let looking = null, again = false;
function look() {
  if (looking) { again = true; return looking; }
  looking = lookOnce().finally(() => { looking = null; if (again) { again = false; look(); } });
  return looking;
}

/* What the plan says: for each profile, the grants to copy and the services to read. Whether each profile is
   signed in to each service is said back, from its cookies alone, so Preferences shows it. */
async function lookOnce() {
  let plan;
  try { plan = await call('/api/sessions/plan'); } catch { return; }   /* the server is away */
  for (const [wid, p] of Object.entries(plan.profiles || {})) {
    const ses = session.fromPartition(profile(wid));
    watch(ses);
    for (const [service, info] of Object.entries(plan.services || {})) {
      const reader = readerOf(service);
      if (!reader) continue;
      if (reader.local) { await local(wid, p, service, reader); continue; }
      const grant = (p.copy || []).includes(service), copied = !!(kept.copied[wid] || {})[service];
      try {
        if (grant) await copy(wid, service, info.domains);
        else if (copied) await uncopy(wid, service, info.domains);
      } catch (err) { console.error(`sessions: ${wid}/${service}: ${err.message}`); }
      if ((p.signout || []).includes(service)) {   /* removed by the owner: signed out here, and said */
        await clear(ses, info.domains).catch(() => {});
        await call(`/api/sessions/${wid}/${service}/report`, { signed: false, error: '' }).catch(() => {});
        delete kept.readers[`${wid}/${service}`]; delete kept.next[`${wid}/${service}`]; keep();
        continue;
      }
      if (grant) continue;   /* a copy of Zero's sign-in: read in Zero */
      const signed = await reader.signedIn(ses) && !await isCopy(wid, ses, reader.cookie, info.domains);
      if (signed !== !!(p.signed || {})[service]) await call(`/api/sessions/${wid}/${service}/report`, { signed, error: '' }).catch(() => {});
      const key = `${wid}/${service}`;
      if (!reader.read) continue;   /* for browsing only */
      if (signed && ((p.send || {})[service] || []).length) await deliver(wid, service, reader, p.send[service]);
      if (signed && (p.read || []).includes(service) && (p.now || []).includes(service)) kept.next[key] = 0;
      if (signed && (p.read || []).includes(service) && (kept.next[key] || 0) <= Date.now()) read(wid, service, reader);
    }
  }
}

/* A local reader, in Zero only and once switched on: whether it can be read (the app is there) is said back, and it
   is read and sends as the others do. */
async function local(wid, p, service, reader) {
  const key = `${wid}/${service}`;
  if (wid !== 'zero') return;
  if ((p.signout || []).includes(service)) {   /* removed by the owner: what it read is forgotten here too */
    await call(`/api/sessions/${wid}/${service}/report`, { signed: false, error: '' }).catch(() => {});
    delete kept.readers[key]; delete kept.next[key]; keep();
    return;
  }
  if (!(p.read || []).includes(service)) return;
  const signed = await reader.signedIn();
  if (signed !== !!(p.signed || {})[service]) await call(`/api/sessions/${wid}/${service}/report`, { signed, error: '' }).catch(() => {});
  if (!signed) return;
  if (((p.send || {})[service] || []).length) await deliver(wid, service, reader, p.send[service]);
  if ((p.now || []).includes(service)) kept.next[key] = 0;
  if ((kept.next[key] || 0) <= Date.now()) read(wid, service, reader);
}

/* A sign-in or a sign-out is seen at once, from the cookie a reader goes by, not at the next look. */
const watched = new WeakSet();
let soon = null;
function watch(ses) {
  if (watched.has(ses)) return;
  watched.add(ses);
  ses.cookies.on('changed', (_e, cookie, cause) => {
    if (!SERVICES.some((s) => (readerOf(s) || {}).cookie === cookie.name) || cause === 'overwrite') return;
    clearTimeout(soon);
    soon = setTimeout(look, 2000);
  });
}

function start(opts) {
  home = opts.home; profile = opts.profile; token = opts.token || '';
  try { kept = { ...kept, ...JSON.parse(fs.readFileSync(file(), 'utf8')) }; } catch { /* first launch */ }
  look();
  setInterval(look, LOOK);
}

module.exports = { start, look };
