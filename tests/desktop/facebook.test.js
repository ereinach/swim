/* The Messenger reader's pure parts (desktop/readers/facebook.js): the chat list's rows, the lines of an open chat, the
   dates the page writes. The lines are as facebook.com/messages drew them on 2026-12-30, names made up. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const reader = require('../../desktop/readers/facebook');

/* Wednesday 30 December 2026, 9:00 in the computer's zone */
const NOW = new Date(2026, 11, 30, 9, 0).getTime();
const local = (y, m, d, h, min) => new Date(y, m, d, h, min).toISOString();

test('row: a 1:1 chat with an unread message', () => {
  const c = reader.row('/messages/t/123456/', ['Active now', 'Ada Sample', 'Unread message:', 'Ada sent an attachment.', '·', '37m'], NOW);
  assert.deepEqual(c, { id: '123456', url: 'https://www.facebook.com/messages/t/123456', title: 'Ada Sample', group: false,
    unread: true, preview: 'Ada sent an attachment.', locked: false, last: new Date(NOW - 37 * 60e3).toISOString() });
});

test('row: a group, by its mark or by its list of names', () => {
  const named = reader.row('/messages/t/9/', ['Active now', 'Group chat: family', 'family', 'Bo: hello', '·', '11h'], NOW);
  assert.equal(named.group, true);
  assert.equal(named.title, 'family');
  assert.equal(named.preview, 'Bo: hello');
  assert.equal(reader.row('/messages/t/8/', ['Ada, Bo', 'Ada: hi', '·', '12h'], NOW).group, true);
});

test('row: an encrypted chat the PIN has not opened is locked', () => {
  const c = reader.row('/messages/t/7/', ['Bo Specimen', 'Messages and calls are secured with end-to-end encryption.', '·', '3h'], NOW);
  assert.equal(c.locked, true);
  assert.deepEqual(reader.preview(c), []);
});

test('row: no chat address, nothing', () => {
  assert.equal(reader.row('/marketplace/', ['Ada'], NOW), null);
});

test('preview: the last message of an unread chat, the owner\'s when it starts with You', () => {
  const theirs = reader.row('/messages/t/1/', ['Ada Sample', 'Unread message:', 'Mon père', '·', '22h'], NOW);
  const [m] = reader.preview(theirs);
  assert.equal(m.text, 'Mon père');
  assert.equal(m.from.name, 'Ada Sample');
  assert.equal(m.me, false);
  const mine = reader.row('/messages/t/2/', ['Bo', 'You: see you', '·', '1d'], NOW);
  assert.deepEqual([reader.preview(mine)[0].text, reader.preview(mine)[0].me], ['see you', true]);
});

test('messages: read from the line the page writes for each, oldest first', () => {
  const c = reader.row('/messages/t/1/', ['Ada Sample', 'ok', '·', '1d'], NOW);
  const got = reader.messages(['Ada Sample', 'Enter, Message sent Tuesday 8:06pm by Ada Sample: On y va?',
    'Message sent Tuesday 8:10pm by You: Oui!', 'Message sent Tuesday 8:10pm by You: Oui!', 'Compose'], c, NOW);
  assert.deepEqual(got.map((m) => [m.from.name, m.text, m.me, m.date]), [
    ['Ada Sample', 'On y va?', false, local(2026, 11, 29, 20, 6)],
    ['You', 'Oui!', true, local(2026, 11, 29, 20, 10)],
  ]);
});

test('messages: the newest one has the id its preview had, so it is kept once', () => {
  const c = reader.row('/messages/t/1/', ['Ada Sample', 'Unread message:', 'ok', '·', '5m'], NOW);
  const before = reader.preview(c)[0];
  const got = reader.messages(['Message sent Today 8:30am by Ada Sample: ok', 'Message sent Today 8:55am by Ada Sample: ok'], { ...c, unread: false }, NOW);
  assert.equal(got.length, 2);
  assert.notEqual(got[0].id, got[1].id);
  assert.equal(got[1].id, before.id);
});

test('when: the dates the page writes', () => {
  assert.equal(reader.when('Today 3:02pm', NOW), local(2026, 11, 30, 15, 2));
  assert.equal(reader.when('Yesterday at 9am', NOW), local(2026, 11, 29, 9, 0));
  assert.equal(reader.when('Tue 8:06 PM', NOW), local(2026, 11, 29, 20, 6));
  assert.equal(reader.when('Wednesday 8:00am', NOW), local(2026, 11, 30, 8, 0));
  assert.equal(reader.when('Wednesday 10:00am', NOW), local(2026, 11, 23, 10, 0));
  assert.equal(reader.when('Dec 12 4:00pm', NOW), local(2026, 11, 12, 16, 0));
  assert.equal(reader.when('December 12, 2025, 4:00 PM', NOW), local(2025, 11, 12, 16, 0));
  assert.equal(reader.when('8:06pm', NOW), local(2026, 11, 30, 20, 6));
  assert.equal(reader.when('a while ago', NOW), '');
});

test('ago: the list\'s ages', () => {
  assert.equal(reader.ago('3h', NOW), new Date(NOW - 3 * 3600e3).toISOString());
  assert.equal(reader.ago('2w', NOW), new Date(NOW - 14 * 86400e3).toISOString());
  assert.equal(reader.ago('', NOW), '');
});
