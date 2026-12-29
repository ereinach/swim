'use strict';
/* The mail search's helpers that need no page (swim/web/mailsearch.js): what the button names, the rows not shown yet. */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '../../swim/web/mailsearch.js'), 'utf8');
const T = new Function('esc', `${src}; return { mailRemoteNames, mailRemoteFresh, mailRemoteMerge, mailRemoteRows, MAIL_REMOTE };`)((s) => String(s));

test('the button names the mailbox by its service, several by their count', () => {
  assert.strictEqual(T.mailRemoteNames([{ app: 'gmail', label: 'me@x.org' }]), 'Gmail');
  assert.strictEqual(T.mailRemoteNames([{ app: 'gmail' }, { app: 'gmail' }]), 'your 2 Gmail mailboxes');
  assert.strictEqual(T.mailRemoteNames([{ app: 'gmail' }, { app: 'outlook' }]), 'your 2 mailboxes');
  assert.strictEqual(T.mailRemoteNames([]), '');
});
test('a conversation the local search shows, or found twice, is drawn once', () => {
  const rows = [{ key: 'a' }, { key: 'b' }, { key: 'b' }, { key: 'c' }];
  assert.deepStrictEqual(T.mailRemoteFresh(rows, ['a']).map((r) => r.key), ['b', 'c']);
});
test('a page more keeps the first and sorts newest first', () => {
  const got = T.mailRemoteMerge([{ key: 'a', date: '2024' }], [{ key: 'b', date: '2025' }, { key: 'a', date: '2026' }]);
  assert.deepStrictEqual(got.map((r) => [r.key, r.date]), [['b', '2025'], ['a', '2024']]);
});
test('before it is asked, a button; with no mailbox that searches, nothing but the notes', () => {
  const mb = { search: { mailboxes: [{ app: 'gmail', label: 'me@x.org' }], unsupported: ['before:'], partial: '' } };
  const html = T.mailRemoteRows('zero', 'before:2020 x', mb, [], 'messages');
  assert.match(html, /id="msall"/);
  assert.match(html, /before: works in Gmail only/);
  assert.strictEqual(T.mailRemoteRows('zero', 'x', { search: { mailboxes: [] } }, [], 'messages'), '');
  assert.strictEqual(T.mailRemoteRows('zero', 'x', mb, [], 'threads'), '');
});
