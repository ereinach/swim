/* Browser profiles synced (swim/cookiesync.py): a profile of one of the owner's own browsers lends its cookies to the
   browser of each workspace ticked for it in Access. Read here, on this computer; never sent to the server.

   - Chrome and its kin keep their cookies in an SQLite file, each value encrypted with a key the browser keeps in the
     system's keychain (macOS: the Keychain asks the owner once; Linux: the secret service, or the browser's fixed
     word). Windows: Chrome locks its cookies to itself since 2024 (app-bound encryption): not read.
   - Firefox and its kin keep them in clear, in cookies.sqlite.
   The file is copied first: the browser holds it open.

   Each profile goes into a partition of its own in each workspace ticked (profiles.js): two profiles never write in the
   same jar, and the browser's bar shows one of them at a time (web/browserprofile.js).
   What was put is remembered (`cookiesync.json` in the app's data: per profile and workspace, each cookie's place and
   a digest of its value). A sync puts only what changed in the owner's browser since the last one, so a sign-in that
   Swim's browser renewed on its own is not undone. A workspace unticked has back out the cookies that were put there
   and that nobody changed since. Every hour, when the window opens, and on the owner's Sync. */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const { execFile } = require('child_process');
const browsers = require('./browsers');

const EVERY = 60 * 60 * 1000;
/* The name each Chromium browser gives its key in the Keychain (`<name> Safe Storage`) and in the secret service. */
const SAFE = { Chrome: ['Chrome', 'chrome'], Edge: ['Microsoft Edge', 'chromium'], Brave: ['Brave', 'brave'],
  Vivaldi: ['Vivaldi', 'chrome'], Chromium: ['Chromium', 'chromium'] };

/* ------------------------------------------------------------------ pure, tested */

/* The key a Chromium browser's cookies are encrypted with, from the word it keeps (macOS: 1003 rounds; Linux: 1). */
const keyOf = (word, rounds) => crypto.pbkdf2Sync(Buffer.from(word, 'utf8'), 'saltysalt', rounds, 16, 'sha1');
/* One encrypted value (hex, as SQLite gives it): 'v10' or 'v11', then AES-128-CBC with an IV of spaces. From the
   file's version 24, the clear text starts with a digest of the cookie's host, 32 bytes, left out. null when the key
   is not the right one. */
function decrypt(hex, keys, version) {
  const buf = Buffer.from(hex, 'hex');
  const tag = buf.subarray(0, 3).toString();
  const key = keys[tag];
  if (!key) return null;
  try {
    const d = crypto.createDecipheriv('aes-128-cbc', key, Buffer.alloc(16, ' '));
    let out = Buffer.concat([d.update(buf.subarray(3)), d.final()]);
    if (version >= 24) out = out.subarray(32);
    return out.toString('utf8');
  } catch { return null; }
}
const SAME_CHROME = { '-1': 'unspecified', 0: 'no_restriction', 1: 'lax', 2: 'strict' };
const SAME_FIREFOX = { 0: 'no_restriction', 1: 'lax', 2: 'strict' };
/* A cookie as the browser keeps it (one row, made alike for both families) -> what Electron's cookies.set takes. */
function toElectron(c) {
  const host = String(c.host || '').replace(/^\./, '');
  const out = { url: `http${c.secure ? 's' : ''}://${host}${c.path || '/'}`, name: c.name, value: c.value, path: c.path || '/',
    secure: !!c.secure, httpOnly: !!c.httpOnly, sameSite: c.sameSite || 'lax' };
  if (String(c.host).startsWith('.')) out.domain = c.host;
  if (c.expires > 0) out.expirationDate = c.expires;
  if (out.sameSite === 'no_restriction' && !out.secure) out.sameSite = 'lax';   /* refused otherwise */
  return out;
}
/* Where a cookie is, as Electron tells it: its domain (with a dot for its subdomains too, the host alone else), path, name. */
const place = (c) => `${c.domain || (c.url ? new URL(c.url).hostname : '')}|${c.path || '/'}|${c.name}`;
const digest = (value) => crypto.createHash('sha256').update(String(value)).digest('hex').slice(0, 16);
/* What one sync does in one workspace: `put` the cookies whose value changed in the owner's browser since the last
   time (`was`: place -> digest), and the new memory. A cookie gone from the owner's browser is left where it is. */
function changes(cookies, was = {}) {
  const put = [], now = {};
  for (const c of cookies) {
    const at = place(c), d = digest(c.value);
    now[at] = d;
    if (was[at] !== d) put.push(c);
  }
  return { put, now };
}
/* Unticked: the cookies to take out, those put here and unchanged since (`have`: Electron's cookies of the workspace). */
function leftovers(have, was = {}) {
  return have.filter((c) => was[place(c)] === digest(c.value));
}

/* ------------------------------------------------------------------ reading a profile */

const run = (cmd, args) => new Promise((ok, no) => execFile(cmd, args, { timeout: 120 * 1000, maxBuffer: 256 * 1024 * 1024 },
  (err, out) => (err ? no(err) : ok(String(out)))));

/* Rows of an SQLite file, read on a copy: Node's own SQLite when there is one, else the sqlite3 command. */
async function rows(file, sql) {
  if (!fs.existsSync(file)) throw new Error(`no cookie file at ${file}`);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'swim-cookies-'));
  try {
    const copy = path.join(dir, 'c.sqlite');
    fs.copyFileSync(file, copy);
    for (const end of ['-wal', '-journal']) if (fs.existsSync(file + end)) fs.copyFileSync(file + end, copy + end);
    let sqlite = null;
    try { sqlite = require('node:sqlite'); } catch { /* an older Node */ }
    if (sqlite && sqlite.DatabaseSync) {
      const db = new sqlite.DatabaseSync(copy);
      try { return db.prepare(sql).all(); } finally { db.close(); }
    }
    const out = await run('sqlite3', ['-json', copy, sql]).catch(() => { throw new Error('reading the cookies needs the sqlite3 command'); });
    return out.trim() ? JSON.parse(out) : [];
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
}

/* The keys a Chromium browser's values may be encrypted with on this system, by their tag. */
async function chromiumKeys(name) {
  const [mac, linux] = SAFE[name] || [name, name.toLowerCase()];
  if (process.platform === 'darwin') {
    const word = (await run('security', ['find-generic-password', '-w', '-s', `${mac} Safe Storage`])
      .catch(() => { throw new Error(`the Keychain did not give ${name}'s key: allow it when macOS asks`); })).trim();
    return { v10: keyOf(word, 1003) };
  }
  if (process.platform === 'win32') throw new Error(`${name} on Windows locks its cookies to itself: sync Firefox instead`);
  const keys = { v10: keyOf('peanuts', 1) };
  const word = (await run('secret-tool', ['lookup', 'application', linux]).catch(() => '')).trim();
  if (word) keys.v11 = keyOf(word, 1);
  return keys;
}

async function chromiumCookies(b, dir) {
  const file = [path.join(dir, 'Network', 'Cookies'), path.join(dir, 'Cookies')].find((f) => fs.existsSync(f));
  if (!file) throw new Error(`no cookies in this profile of ${b.name}`);
  const keys = await chromiumKeys(b.name);
  const meta = await rows(file, "SELECT value FROM meta WHERE key = 'version'").catch(() => []);
  const version = Number((meta[0] || {}).value || 0);
  const now = Date.now() / 1000;
  const got = await rows(file, `SELECT host_key AS host, name, value, hex(encrypted_value) AS ev, path, is_secure AS secure,
    is_httponly AS httpOnly, samesite, CAST(expires_utc / 1000000 - 11644473600 AS INTEGER) AS expires, has_expires AS lasts,
    top_frame_site_key AS top FROM cookies`);
  const out = [];
  for (const r of got) {
    if (r.top) continue;   /* a cookie kept for one site inside another (partitioned): not ours to put */
    const value = r.ev ? decrypt(r.ev, keys, version) : r.value;
    if (value === null) continue;
    const expires = r.lasts ? Number(r.expires) : 0;
    if (expires && expires < now) continue;
    out.push(toElectron({ host: r.host, name: r.name, value, path: r.path, secure: r.secure, httpOnly: r.httpOnly,
      sameSite: SAME_CHROME[r.samesite] || 'unspecified', expires }));
  }
  return out;
}

async function firefoxCookies(b, dir) {
  const now = Date.now() / 1000;
  const got = await rows(path.join(dir, 'cookies.sqlite'), `SELECT host, name, value, path, isSecure AS secure, isHttpOnly AS httpOnly,
    sameSite, expiry, originAttributes AS attrs FROM moz_cookies`);
  const out = [];
  for (const r of got) {
    if (r.attrs) continue;   /* a container's or a partitioned cookie */
    let expires = Number(r.expiry) || 0;
    if (expires > 1e11) expires = Math.floor(expires / 1000);   /* newer Firefox keeps milliseconds */
    if (expires && expires < now) continue;
    out.push(toElectron({ host: r.host, name: r.name, value: r.value, path: r.path, secure: r.secure, httpOnly: r.httpOnly,
      sameSite: SAME_FIREFOX[r.sameSite] || 'lax', expires }));
  }
  return out;
}

/* The cookies of one profile, or why they cannot be read. */
async function read(browserName, profileId) {
  const b = browsers.list({ all: true }).find((x) => x.name === browserName);
  if (!b) throw new Error(`${browserName} is not on this computer`);
  const p = b.profiles.find((x) => x.id === profileId);
  if (!p) throw new Error(`${browserName} has no profile ${profileId} on this computer`);
  if (b.kind === 'chromium') return chromiumCookies(b, p.dir);
  if (b.kind === 'firefox') return firefoxCookies(b, p.dir);
  throw new Error(`${browserName}'s cookies cannot be read from outside`);
}

/* For Access: the browsers whose cookies can be read here, each with every profile. */
const available = () => browsers.list({ all: true }).filter((b) => (b.kind === 'chromium' && process.platform !== 'win32') || b.kind === 'firefox')
  .map((b) => ({ name: b.name, profiles: b.profiles.map((p) => ({ id: p.id, name: p.name, account: p.account })) }));

/* ------------------------------------------------------------------ the server, and the workspaces' browsers */

let home = '', profile = null, token = '', busy = null, kept = {}, last = null;
/* What was kept before each profile had its own partition: all of them went into the workspace's own. Taken back out of it
   at the first sync, so Swim's own profile keeps only the sign-ins made in Swim. */
let before = null;
const electron = () => require('electron');
const file = () => path.join(electron().app.getPath('userData'), 'cookiesync.json');
const save = () => { try { fs.writeFileSync(file(), JSON.stringify({ v: 2, kept })); } catch { /* kept at the next sync */ } };
const ses = (wid, pid) => electron().session.fromPartition(profile(wid, pid));

async function call(route, body) {
  const auth = token ? { Authorization: 'Bearer ' + token } : {};
  const r = await fetch(home + route, body === undefined ? { headers: auth } : {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Swim': '1', ...auth }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(`${route}: ${r.status}`);
  return r.json();
}

async function putIn(wid, pid, cookies, was) {
  const { put, now } = changes(cookies, was);
  const s = ses(wid, pid);
  for (const c of put) await s.cookies.set(c).catch(() => { delete now[place(c)]; });   /* refused: tried again next time */
  return now;
}

async function takeOut(wid, pid, was) {
  const s = ses(wid, pid);
  for (const c of leftovers(await s.cookies.get({}), was)) {
    const url = `http${c.secure ? 's' : ''}://${c.domain.replace(/^\./, '')}${c.path || '/'}`;
    await s.cookies.remove(url, c.name).catch(() => {});
  }
}

/* One sync: every profile in the plan, or one (`only`). Never two at once. Answers whether the server was reached. */
function sync(only) {
  if (busy) return busy.then(() => (only ? sync(only) : true));
  busy = (async () => {
    try {
      const plan = last = (await call('/api/browsers/plan')).plan || [];
      if (before) {   /* once: what went into the workspaces' own partitions before, out of them */
        for (const [id, at] of Object.entries(before)) for (const [wid, was] of Object.entries(at || {})) await takeOut(wid, '', was).catch(() => {});
        before = null;
      }
      for (const p of plan) {
        if (only && p.id !== only) continue;
        const mine = kept[p.id] = kept[p.id] || {};
        for (const wid of Object.keys(mine)) if (!p.to.includes(wid)) { await takeOut(wid, p.id, mine[wid]).catch(() => {}); delete mine[wid]; }
        let cookies;
        try { cookies = await read(p.browser, p.profile); } catch (err) {
          await call(`/api/browsers/${encodeURIComponent(p.id)}/synced`, { error: err.message }).catch(() => {});
          continue;
        }
        for (const wid of p.to) mine[wid] = await putIn(wid, p.id, cookies, mine[wid]);
        save();
        await call(`/api/browsers/${encodeURIComponent(p.id)}/synced`, { count: cookies.length }).catch(() => {});
      }
      if (!only) {   /* a profile no longer synced: what it put is taken back out */
        for (const id of Object.keys(kept).filter((k) => !plan.some((p) => p.id === k))) {
          for (const [wid, was] of Object.entries(kept[id])) await takeOut(wid, id, was).catch(() => {});
          delete kept[id];
        }
      }
      save();
      return true;
    } catch { return false; }   /* the server is away, or an older one that syncs nothing */
    finally { busy = null; }
  })();
  return busy;
}

/* The profiles a workspace may show, as the last plan said ({ id, name, account }), or null before the first one. */
function offered(wid) {
  if (!last) return null;
  return last.filter((p) => p.to.includes(wid)).map((p) => ({ id: p.id, name: p.name || p.profile, account: p.account || '', browser: p.browser }));
}
/* The plan read again now (the bar's menu opens): the ticks may have changed since the last sync. */
async function refresh() {
  try { last = (await call('/api/browsers/plan')).plan || []; } catch { /* the last one stays */ }
  return last;
}

function start(opts) {
  ({ home, profile, token } = opts);
  let got = {};
  try { got = JSON.parse(fs.readFileSync(file(), 'utf8')) || {}; } catch { got = {}; }
  if (got.v === 2) kept = got.kept || {};
  else { kept = {}; before = Object.keys(got).length ? got : null; }
  sync();
  setInterval(sync, EVERY);
}

module.exports = { start, sync, offered, refresh, available, read, rows, chromiumCookies, firefoxCookies, keyOf, decrypt, toElectron, changes, leftovers, place, digest };
