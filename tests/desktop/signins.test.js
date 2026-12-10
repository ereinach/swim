/* Shared sign-ins (desktop/signins.js): a cookie's two forms, what tells one sign-in from another, and who wins. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { within, toShared, toProfile, mark, decide } = require('../../desktop/signins');
const page = require('../../swim/page.js');

test('a cookie goes to the server and comes back the same', () => {
  const wide = { name: 'sid', value: 'abc', domain: '.venn.ca', hostOnly: false, path: '/', secure: true, httpOnly: true, session: false, expirationDate: 1900000000, sameSite: 'no_restriction' };
  const shared = toShared(wide);
  assert.deepEqual(shared, { name: 'sid', value: 'abc', domain: '.venn.ca', path: '/', expires: 1900000000, httpOnly: true, secure: true, sameSite: 'None' });
  assert.deepEqual(toProfile(shared), { url: 'https://venn.ca/', name: 'sid', value: 'abc', path: '/', secure: true, httpOnly: true, sameSite: 'no_restriction', domain: '.venn.ca', expirationDate: 1900000000 });
  /* one host only, for the time the browser is open: no domain, no end date */
  const own = toProfile(toShared({ name: 't', value: '1', domain: 'app.venn.ca', hostOnly: true, path: '/x', secure: false, httpOnly: false, session: true, sameSite: 'unspecified' }));
  assert.deepEqual(own, { url: 'http://app.venn.ca/x', name: 't', value: '1', path: '/x', secure: false, httpOnly: false, sameSite: 'lax' });
});

test('a site holds its own hosts only', () => {
  assert.ok(within('.app.venn.ca', 'venn.ca') && within('venn.ca', 'venn.ca'));
  assert.ok(!within('notvenn.ca', 'venn.ca') && !within('venn.ca.evil.example', 'venn.ca'));
});

test('a sign-in is told by its values, not its end dates or its order', () => {
  const a = { name: 'a', value: '1', domain: '.venn.ca', path: '/', expires: 5 }, b = { name: 'b', value: '2', domain: '.venn.ca', path: '/', expires: 6 };
  const store = [{ origin: 'https://app.venn.ca', localStorage: [{ name: 'k', value: 'v' }] }];
  assert.equal(mark([a, b], store), mark([{ ...b, expires: 9 }, a], store));
  assert.notEqual(mark([a, b], store), mark([a, { ...b, value: '3' }], store));
  assert.notEqual(mark([a, b], store), mark([a, b], []));
});

test('this computer wins when both changed; the server is taken only when this computer has no news', () => {
  assert.equal(decide({ rev: 0, by: '' }, undefined, 'm1'), 'push');                             /* just shared */
  assert.equal(decide({ rev: 1, by: 'mac' }, { rev: 1, mark: 'm1' }, 'm1'), 'rest');
  assert.equal(decide({ rev: 1, by: 'mac' }, { rev: 1, mark: 'm1' }, 'm2'), 'push');             /* the owner signed in again */
  assert.equal(decide({ rev: 2, by: 'server' }, { rev: 1, mark: 'm1' }, 'm1'), 'pull');          /* the night's work */
  assert.equal(decide({ rev: 2, by: 'server' }, { rev: 1, mark: 'm1' }, 'm2'), 'push');          /* both: this computer */
  assert.equal(decide({ rev: 2, by: 'mac' }, { rev: 1, mark: 'm1' }, 'm1'), 'push');             /* another window sent it: said again, nothing changes */
});

test('what runs in the page is one file for both browsers', () => {
  assert.equal(typeof page.look, 'function');
  assert.equal(typeof page.touch, 'function');
  assert.ok(page.FINAL.test('Submit the return') && !page.FINAL.test('Next'));
  assert.equal(require('../../desktop/pilot').look, page.look);
});
