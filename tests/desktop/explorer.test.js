'use strict';
/* The explorer's helpers that need no page (swim/web/explorer.js): the folders of a path, a fuzzy filter, a typed path. */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '../../swim/web/explorer.js'), 'utf8').split('/* ------------------------------------------------------------ the component')[0];
const T = new Function('S', 'api', 'esc', `${src}; return { xChain, xJoin, xBase, xRoot, xFuzzy, xIsPath, xSize, xDate, xKind };`)({}, () => {}, (s) => s);

test('the columns run from the anchor down to the folder, else from the root', () => {
  assert.deepStrictEqual(T.xChain('/Users/me', '/Users/me/code/swim'), ['/Users/me', '/Users/me/code', '/Users/me/code/swim']);
  assert.deepStrictEqual(T.xChain('/Users/me', '/Users/me'), ['/Users/me']);
  assert.deepStrictEqual(T.xChain('/Users/me', '/srv/logs'), ['/', '/srv', '/srv/logs']);
  assert.deepStrictEqual(T.xChain('/Users/me', '/Users/meg'), ['/', '/Users', '/Users/meg']);   /* a name that only starts the same */
  assert.deepStrictEqual(T.xChain('', '/'), ['/']);
  assert.deepStrictEqual(T.xChain('C:\\Users\\me', 'C:\\Users\\me\\code'), ['C:\\Users\\me', 'C:\\Users\\me\\code']);
  assert.deepStrictEqual(T.xChain('C:\\', 'C:\\Windows'), ['C:\\', 'C:\\Windows']);
});
test('names and joins on both kinds of path', () => {
  assert.strictEqual(T.xJoin('/', 'srv'), '/srv');
  assert.strictEqual(T.xJoin('/srv', 'logs'), '/srv/logs');
  assert.strictEqual(T.xJoin('C:\\Users', 'me'), 'C:\\Users\\me');
  assert.strictEqual(T.xBase('/srv/logs'), 'logs');
  assert.strictEqual(T.xBase('/'), '/');
  assert.strictEqual(T.xRoot('D:\\x'), 'D:\\');
});
test('the filter takes letters in order and ranks a word start first', () => {
  assert.ok(T.xFuzzy('cpt', 'CONCEPTS.md'));
  assert.strictEqual(T.xFuzzy('xyz', 'CONCEPTS.md'), null);
  assert.deepStrictEqual(T.xFuzzy('st', 'store.py').at, [0, 1]);
  assert.ok(T.xFuzzy('sp', 'store.py').score > T.xFuzzy('sp', 'aspen').score - 100);
  assert.ok(T.xFuzzy('read', 'README.md').score > T.xFuzzy('read', 'thread_readme').score);
});
test('a typed path is told apart from a filter', () => {
  for (const p of ['/srv', '~', '~/code', 'C:\\Users']) assert.ok(T.xIsPath(p), p);
  for (const q of ['code', 'src/app', '~x']) assert.ok(!T.xIsPath(q), q);
});
test('sizes, dates and kinds as the rows show them', () => {
  assert.strictEqual(T.xSize(3), '3 B');
  assert.strictEqual(T.xSize(42110), '42 KB');
  assert.strictEqual(T.xSize(1840220), '1.8 MB');
  const now = new Date('2026-12-12T10:00:00').getTime(), at = (s) => new Date(s).getTime() / 1000;
  assert.strictEqual(T.xDate(at('2026-12-12T08:05:00'), now), 'Today 08:05');
  assert.strictEqual(T.xDate(at('2026-12-11T08:05:00'), now, true), 'Yesterday');
  assert.strictEqual(T.xDate(at('2026-11-02T08:05:00'), now), 'Nov 2');
  assert.strictEqual(T.xKind({ name: 'a.PNG' }), 'image');
  assert.strictEqual(T.xKind({ name: '.env' }), 'file');
  assert.strictEqual(T.xKind({ name: 'x', dir: true }), 'folder');
});
