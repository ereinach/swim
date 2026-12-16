/* Panes at rest (desktop/rest.js): which pages are unloaded, and which are left alone. Never frozen. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const rest = require('../../desktop/rest');

const MIN = 60 * 1000, now = 1000 * MIN;
const ago = (min) => now - min * MIN;

/* Chromium's freeze through the debugger (Page.setWebLifecycleState "frozen") also marks the page hidden, and "active"
   only unfreezes it: a pane frozen once came back on screen as a still picture that took no click nor wheel. */
test('a page out of view is never frozen: left alone until it is unloaded', () => {
  const got = rest.plan([
    { place: 'w/t/shown', left: 0, busy: false },
    { place: 'w/t/just', left: ago(2), busy: false },
    { place: 'w/t/idle', left: ago(6), busy: false },
    { place: 'w/t/long', left: ago(40), busy: false },
  ], now);
  assert.deepEqual(got, { unload: [] });
  const main = fs.readFileSync(path.join(__dirname, '../../desktop/main.js'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
  assert.doesNotMatch(main, /setWebLifecycleState/, 'the browser pane must not freeze pages through the debugger');
});

test('a busy page (a meeting, sound, an agent at work, its console open) is never unloaded', () => {
  const got = rest.plan([
    { place: 'w/t/meeting', left: ago(300), busy: true },
    { place: 'w/t/idle', left: ago(300), busy: false },
  ], now);
  assert.deepEqual(got, { unload: ['w/t/idle'] });
});

test('after an hour out of view a page is unloaded', () => {
  const got = rest.plan([
    { place: 'w/t/old', left: ago(61), busy: false },
    { place: 'w/t/idle', left: ago(30), busy: false },
  ], now);
  assert.deepEqual(got, { unload: ['w/t/old'] });
});

test('more pages loaded than kept: the ones left longest ago are unloaded first, never the one on screen', () => {
  const list = [{ place: 'shown', left: 0, busy: false}, { place: 'busy', left: ago(50), busy: true}];
  for (let i = 1; i <= 9; i++) list.push({ place: 'p' + i, left: ago(i), busy: false });
  const got = rest.plan(list, now);   /* 11 loaded, 8 kept: the three left longest ago go */
  assert.deepEqual(got.unload, ['p9', 'p8', 'p7']);
  /* nothing idle to unload: it stays over the count rather than close what is in use */
  const busy = Array.from({ length: 12 }, (x, i) => ({ place: 'b' + i, left: ago(90), busy: true}));
  assert.deepEqual(rest.plan(busy, now), { unload: [] });
  /* a page left a few seconds ago is not unloaded for the count yet: its scroll and form values are not kept yet */
  const just = Array.from({ length: 10 }, (x, i) => ({ place: 'j' + i, left: now - 5000, busy: false}));
  assert.deepEqual(rest.plan(just, now), { unload: [] });
});

test('what is kept of an unloaded page: its history around where it was', () => {
  assert.equal(rest.remember([], 0), null);
  const e = Array.from({ length: 50 }, (x, i) => ({ url: 'https://x.example/' + i, title: String(i), pageState: 's' + i }));
  const k = rest.remember(e, 40);
  assert.equal(k.entries.length, 20);
  assert.equal(k.entries[k.index].url, 'https://x.example/40');
  assert.equal(k.url, 'https://x.example/40');
  const end = rest.remember(e, 49);
  assert.equal(end.entries[end.index].url, 'https://x.example/49');
  assert.equal(end.entries.length, 20);
  const few = rest.remember(e.slice(0, 3), 1);
  assert.deepEqual([few.entries.length, few.index], [3, 1]);
});
