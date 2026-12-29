/* A conversation on screen kept up to date (swim/web/mailwatch.js): only the messages not drawn yet are added. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const page = {};
vm.createContext(page);
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', '..', 'swim', 'web', 'mailwatch.js'), 'utf8') + '\nthis.fns = { mailNew };', page);
const { mailNew } = page.fns;

test('the new messages are those not drawn, in order, never a draft', () => {
  const ms = [{ key: 'a' }, { key: 'b' }, { key: 'd', draft: true }, { key: 'c' }, { key: '' }];
  assert.deepEqual(mailNew(new Set(['a']), ms).map((m) => m.key), ['b', 'c']);
  assert.equal(mailNew(new Set(['a', 'b', 'c']), ms).length, 0);
  assert.equal(mailNew(new Set(), undefined).length, 0);
});
