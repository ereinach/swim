/* Screen sharing's own dialog (desktop/share.js), where the system's picker is not there: what it offers. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { choices } = require('../../desktop/share');

test('the screens first, then the windows, not Swim itself, a few at most', () => {
  const src = [{ id: 'window:1', name: 'Figma' }, { id: 'screen:0', name: 'Screen 1' }, { id: 'window:2', name: 'Swim' },
    { id: 'window:3', name: '' }, ...Array.from({ length: 12 }, (_, i) => ({ id: `window:${10 + i}`, name: `W${i}` }))];
  const got = choices(src).map((c) => c.label);
  assert.equal(got[0], 'Entire screen');
  assert.equal(got[1], 'Figma');
  assert.ok(!got.includes('Swim') && !got.includes(''));
  assert.equal(got.length, 1 + 8);
});

test('two screens are numbered', () => {
  assert.deepEqual(choices([{ id: 'screen:0', name: 'A' }, { id: 'screen:1', name: 'B' }]).map((c) => c.label), ['Screen 1', 'Screen 2']);
});
