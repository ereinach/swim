/* Browser profiles synced (desktop/cookies.js): reading Chrome's and Firefox's cookie files, and what a sync puts and takes back. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('crypto');
const fs = require('fs');
const os = require('os');
const path = require('path');
const c = require('../../desktop/cookies');

const sqlite = (() => { try { return require('node:sqlite'); } catch { return null; } })();
const FUTURE = Math.floor(Date.now() / 1000) + 86400 * 30;
const chromeTime = (s) => (BigInt(s) + 11644473600n) * 1000000n;

/* What Chrome writes on Linux with no secret service: 'v10', then AES-128-CBC with the key from 'peanuts'. */
function encrypt(text, host, version) {
  const e = crypto.createCipheriv('aes-128-cbc', c.keyOf('peanuts', 1), Buffer.alloc(16, ' '));
  const clear = version >= 24 ? Buffer.concat([crypto.createHash('sha256').update(host).digest(), Buffer.from(text)]) : Buffer.from(text);
  return Buffer.concat([Buffer.from('v10'), e.update(clear), e.final()]);
}

test('an encrypted value is read back, with or without the host digest of newer files', () => {
  const keys = { v10: c.keyOf('peanuts', 1) };
  assert.equal(c.decrypt(encrypt('abc', '.x.com', 23).toString('hex'), keys, 23), 'abc');
  assert.equal(c.decrypt(encrypt('abc', '.x.com', 24).toString('hex'), keys, 24), 'abc');
  assert.equal(c.decrypt(encrypt('abc', '.x.com', 24).toString('hex'), { v10: c.keyOf('wrong', 1) }, 24), null);
  assert.equal(c.decrypt(Buffer.from('v20xxxx').toString('hex'), keys, 24), null);   /* Windows' app-bound: not ours */
});

test('a cookie becomes what Electron takes', () => {
  assert.deepEqual(c.toElectron({ host: '.x.com', name: 's', value: '1', path: '/', secure: 1, httpOnly: 1, sameSite: 'no_restriction', expires: 5 }),
    { url: 'https://x.com/', name: 's', value: '1', path: '/', secure: true, httpOnly: true, sameSite: 'no_restriction', domain: '.x.com', expirationDate: 5 });
  assert.deepEqual(c.toElectron({ host: 'app.x.com', name: 't', value: '2', path: '/a', secure: 0, httpOnly: 0, sameSite: 'no_restriction', expires: 0 }),
    { url: 'http://app.x.com/a', name: 't', value: '2', path: '/a', secure: false, httpOnly: false, sameSite: 'lax' });
});

test('a sync puts only what changed in the owner\'s browser, and an untick takes back only what nobody changed', () => {
  const a = c.toElectron({ host: '.x.com', name: 'a', value: '1', path: '/', secure: 1 }), b = c.toElectron({ host: 'x.com', name: 'b', value: '2', path: '/', secure: 1 });
  const first = c.changes([a, b]);
  assert.equal(first.put.length, 2);
  const again = c.changes([a, { ...b, value: '3' }], first.now);
  assert.deepEqual(again.put.map((x) => x.name), ['b']);
  /* in the workspace: a as put, b renewed by the site since */
  const have = [{ domain: '.x.com', path: '/', name: 'a', value: '1' }, { domain: 'x.com', path: '/', name: 'b', value: '9' }, { domain: 'y.com', path: '/', name: 'z', value: '0' }];
  assert.deepEqual(c.leftovers(have, again.now).map((x) => x.name), ['a']);
});

test('Chrome\'s and Firefox\'s files are read', { skip: !sqlite || process.platform !== 'linux' }, async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cookies-test-'));
  try {
    const chrome = new sqlite.DatabaseSync(path.join(dir, 'Cookies'));
    chrome.exec(`CREATE TABLE meta (key TEXT, value TEXT); INSERT INTO meta VALUES ('version', '24');
      CREATE TABLE cookies (host_key TEXT, top_frame_site_key TEXT, name TEXT, value TEXT, encrypted_value BLOB, path TEXT,
        expires_utc INTEGER, is_secure INTEGER, is_httponly INTEGER, has_expires INTEGER, samesite INTEGER)`);
    const add = chrome.prepare('INSERT INTO cookies VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)');
    add.run('.x.com', '', 'sid', '', encrypt('secret', '.x.com', 24), '/', chromeTime(FUTURE), 1, 1, 1, 0);
    add.run('x.com', '', 'old', '', encrypt('gone', 'x.com', 24), '/', chromeTime(1000), 1, 0, 1, 1);   /* expired */
    add.run('.y.com', 'https://x.com', 'embed', '', encrypt('p', '.y.com', 24), '/', 0, 1, 0, 0, 0);    /* partitioned */
    add.run('x.com', '', 'plain', 'v', Buffer.alloc(0), '/', 0, 0, 0, 0, -1);                        /* for the session */
    chrome.close();
    const got = await c.chromiumCookies({ name: 'Chromium' }, dir);
    assert.deepEqual(got.map((x) => [x.name, x.value]).sort(), [['plain', 'v'], ['sid', 'secret']]);
    assert.equal(got.find((x) => x.name === 'sid').expirationDate, FUTURE);
    assert.equal(got.find((x) => x.name === 'plain').expirationDate, undefined);

    const fox = new sqlite.DatabaseSync(path.join(dir, 'cookies.sqlite'));
    fox.exec(`CREATE TABLE moz_cookies (host TEXT, name TEXT, value TEXT, path TEXT, expiry INTEGER, isSecure INTEGER,
      isHttpOnly INTEGER, sameSite INTEGER, originAttributes TEXT)`);
    const put = fox.prepare('INSERT INTO moz_cookies VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)');
    put.run('.x.com', 'ms', '1', '/', FUTURE * 1000, 1, 0, 1, '');
    put.run('x.com', 's', '2', '/', FUTURE, 1, 0, 2, '');
    put.run('x.com', 'box', '3', '/', FUTURE, 1, 0, 2, '^userContextId=1');
    fox.close();
    const ff = await c.firefoxCookies({ name: 'Firefox' }, dir);
    assert.deepEqual(ff.map((x) => [x.name, x.expirationDate, x.sameSite]), [['ms', FUTURE, 'lax'], ['s', FUTURE, 'strict']]);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});
