/* Zero delegates (swim/web/across.js): who signs a message in each view of a thread Zero started, the mark on what
   the owner sends from Zero, and under which reply a started thread's card goes. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');

const { acrossWho, acrossVia, acrossPlace, acrossState, ACROSS_ZERO } = require(path.join(__dirname, '..', '..', 'swim', 'web', 'across.js'));

const t = { origin: 'z1' };
const brief = { who: ACROSS_ZERO, role: 'user' }, typed = { who: 'You', role: 'user', via: 'zero' }, there = { who: 'You', role: 'user' };

test('in its project, a thread Zero started reads as Zero and the agent', () => {
  assert.equal(acrossWho(t, brief, false, 'Zero'), 'Zero');
  assert.equal(acrossWho(t, typed, false, 'Zero'), 'Zero');
  assert.equal(acrossWho(t, there, false, 'Zero'), 'You');   /* typed in the project itself */
});
test('from Zero, it reads as the owner and the agent', () => {
  assert.equal(acrossWho(t, brief, true, 'Zero'), 'You, written by Zero');
  assert.equal(acrossWho(t, typed, true, 'Zero'), 'You');
});
test('any other thread is signed as written', () => {
  assert.equal(acrossWho({}, brief, false, 'Zero'), ACROSS_ZERO);
  assert.equal(acrossWho({}, there, true, 'Zero'), 'You');
});
test('only a message sent to a thread from Zero is marked', () => {
  assert.deepEqual(acrossVia('/ws/swim/threads/a/messages', 'POST', { text: 'go' }, true), { text: 'go', via: 'zero' });
  assert.deepEqual(acrossVia('/ws/swim/threads/a/messages', 'POST', { text: 'go' }, false), { text: 'go' });
  assert.deepEqual(acrossVia('/ws/swim/threads/a', 'PATCH', { title: 'x' }, true), { title: 'x' });
  assert.equal(acrossVia('/ws/swim/threads/a/merge', 'POST', undefined, true), undefined);
});
test('a card goes under the reply of the turn that started its thread, or at the end while it runs', () => {
  const messages = [{ role: 'user', time: '2026-12-09T10:00:00' }, { role: 'agent', time: '2026-12-09T10:01:00' },
    { role: 'user', time: '2026-12-09T11:00:00' }, { role: 'agent', time: '2026-12-09T11:02:00' }];
  const at = acrossPlace(messages, [{ id: 'a', created: '2026-12-09T10:00:30' }, { id: 'b', created: '2026-12-09T11:01:00' }, { id: 'c', created: '2026-12-09T12:00:00' }]);
  assert.deepEqual([at[1].map((x) => x.id), at[3].map((x) => x.id), at[-1].map((x) => x.id)], [['a'], ['b'], ['c']]);
  assert.deepEqual(acrossPlace(messages, undefined), {});
});
test('a card says how its thread is going', () => {
  assert.deepEqual(acrossState({ running: true, activity: 'Reading files' }), ['working', 'Reading files']);
  assert.deepEqual(acrossState({ running: true, approval: 'Bash' }), ['asking', 'Wants to use Bash']);
  assert.equal(acrossState({ needs_you: true })[0], 'waiting');
  assert.deepEqual(acrossState({ archived: true }), ['', 'Archived']);
  assert.deepEqual(acrossState({ agent: true }), ['done', 'Replied']);
});
