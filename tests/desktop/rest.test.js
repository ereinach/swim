/* Panes at rest (desktop/rest.js): which pages are frozen, which are unloaded, and which are left alone. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const rest = require('../../desktop/rest');

const MIN = 60 * 1000, now = 1000 * MIN;
const ago = (min) => now - min * MIN;

test('a page out of view for five minutes is frozen; one on screen or just left is not', () => {
  const got = rest.plan([
    { place: 'w/t/shown', left: 0, busy: false, frozen: false },
    { place: 'w/t/just', left: ago(2), busy: false, frozen: false },
    { place: 'w/t/idle', left: ago(6), busy: false, frozen: false },
    { place: 'w/t/already', left: ago(20), busy: false, frozen: true },
  ], now);
  assert.deepEqual(got, { freeze: ['w/t/idle'], unload: [] });
});

test('a busy page (a meeting, sound, an agent at work, its console open) is never frozen nor unloaded', () => {
  const got = rest.plan([
    { place: 'w/t/meeting', left: ago(300), busy: true, frozen: false },
    { place: 'w/t/idle', left: ago(300), busy: false, frozen: true },
  ], now);
  assert.deepEqual(got, { freeze: [], unload: ['w/t/idle'] });
});

test('after an hour out of view a page is unloaded, frozen or not', () => {
  const got = rest.plan([
    { place: 'w/t/old', left: ago(61), busy: false, frozen: true },
    { place: 'w/t/idle', left: ago(30), busy: false, frozen: true },
  ], now);
  assert.deepEqual(got, { freeze: [], unload: ['w/t/old'] });
});

test('more pages loaded than kept: the ones left longest ago are unloaded first, never the one on screen', () => {
  const list = [{ place: 'shown', left: 0, busy: false, frozen: false }, { place: 'busy', left: ago(50), busy: true, frozen: false }];
  for (let i = 1; i <= 9; i++) list.push({ place: 'p' + i, left: ago(i), busy: false, frozen: i >= 5 });
  const got = rest.plan(list, now);   /* 11 loaded, 8 kept: the three left longest ago go */
  assert.deepEqual(got.unload, ['p9', 'p8', 'p7']);
  assert.deepEqual(got.freeze, []);   /* p5 and p6 are frozen already; p1 to p4 left less than five minutes ago */
  /* nothing idle to unload: it stays over the count rather than close what is in use */
  const busy = Array.from({ length: 12 }, (x, i) => ({ place: 'b' + i, left: ago(90), busy: true, frozen: false }));
  assert.deepEqual(rest.plan(busy, now), { freeze: [], unload: [] });
  /* a page left a few seconds ago is not unloaded for the count yet: its scroll and form values are not kept yet */
  const just = Array.from({ length: 10 }, (x, i) => ({ place: 'j' + i, left: now - 5000, busy: false, frozen: false }));
  assert.deepEqual(rest.plan(just, now), { freeze: [], unload: [] });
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
