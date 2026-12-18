/* The browser's panes (desktop/panes.js): one per thread, one more per workspace outside its threads. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const panes = require('../../desktop/panes');

test('a place is a thread, or a workspace outside its threads', () => {
  assert.equal(panes.key('kestrel', '123'), 'kestrel/t/123');
  assert.equal(panes.key('kestrel'), 'kestrel');
  assert.equal(panes.key('', ''), 'zero');
  assert.equal(panes.widOf('kestrel/t/123'), 'kestrel');
  assert.equal(panes.tidOf('kestrel/t/123'), '123');
  assert.equal(panes.tidOf('kestrel'), '');
  /* a further tab of a place is a pane of its own, at the same place */
  assert.equal(panes.key('kestrel', '123', 'b:x1'), 'kestrel/t/123#b:x1');
  assert.equal(panes.placeOfKey('kestrel/t/123#b:x1'), 'kestrel/t/123');
  assert.deepEqual([panes.widOf('kestrel/t/123#b:x1'), panes.tidOf('kestrel/t/123#b:x1'), panes.tabOf('kestrel/t/123#b:x1')], ['kestrel', '123', 'b:x1']);
  assert.equal(panes.tabOf('kestrel'), '');
});

test('the place a window is at, from its address', () => {
  const home = 'http://127.0.0.1:4747/';
  assert.equal(panes.placeOf(home + '#/w/kestrel/t/123'), 'kestrel/t/123');
  assert.equal(panes.placeOf(home + '#/w/kestrel/tasks'), 'kestrel');
  assert.equal(panes.placeOf(home), 'zero');
  assert.equal(panes.placeOf(home + '#/day'), 'zero');
  assert.equal(panes.placeOf(home + '#/w/zero/t/9'), 'zero/t/9');
  assert.equal(panes.placeOf(home + '#/w/zero/t/kestrel/123'), 'kestrel/t/123');   /* a project's thread read from Zero */
  assert.equal(panes.placeOf(home + '#/w/my%20ws/t/1'), 'my ws/t/1');
});

test('a command of the bar is for the pane it names, else the one on screen, never one put away', () => {
  const meeting = { name: 'meeting' }, page = { name: 'page' };
  const views = new Map([['zero', meeting], ['kestrel/t/123', page]]);
  /* the meeting left the screen (it floats): nothing is on screen, so an unnamed reload reaches nothing */
  assert.equal(panes.aim(views, '', null), null);
  assert.equal(panes.aim(views, '', page), page);
  /* named: that pane, on screen or not; a tab with no pane yet (the browser's home) reaches nothing, not the meeting */
  assert.equal(panes.aim(views, 'kestrel/t/123', null), page);
  assert.equal(panes.aim(views, 'kestrel/t/123#b:x1', meeting), null);
});
