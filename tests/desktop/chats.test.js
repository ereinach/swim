/* The X and Instagram readers' pure parts (desktop/readers/x.js, instagram.js): what they make of the answers x.com's and
   instagram.com's own pages are sent, in the shapes those pages get. Run by `uv run pytest` (tests/test_desktop.py). */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const x = require('../../desktop/readers/x');
const ig = require('../../desktop/readers/instagram');
const facebook = require('../../desktop/readers/facebook');

const T = 1794000000000;

test('x: the owner is read from the twid cookie', () => {
  assert.equal(x.meOf('u%3D1234567'), '1234567');
  assert.equal(x.meOf('"u=42"'), '42');
  assert.equal(x.meOf(''), '');
});

const XINBOX = { inbox_initial_state: {
  users: { 1: { id_str: '1', name: 'Owner', screen_name: 'owner' }, 2: { id_str: '2', name: 'Ada Sample', screen_name: 'ada' }, 3: { id_str: '3', name: 'Bob', screen_name: 'bob' } },
  conversations: {
    '1-2': { conversation_id: '1-2', type: 'ONE_TO_ONE', sort_timestamp: String(T + 3000), sort_event_id: '900', last_read_event_id: '800', participants: [{ user_id: '1' }, { user_id: '2' }] },
    g1: { conversation_id: 'g1', type: 'GROUP_DM', name: 'Project', sort_timestamp: String(T + 1000), sort_event_id: '700', last_read_event_id: '700', participants: [{ user_id: '1' }, { user_id: '2' }, { user_id: '3' }] },
  },
  entries: [
    { message: { id: '900', time: String(T + 3000), conversation_id: '1-2', message_data: { id: '900', sender_id: '2', text: 'Hello there' } } },
    { message: { id: '899', time: String(T + 2000), conversation_id: '1-2', message_data: { id: '899', sender_id: '1', text: 'Hi Ada' } } },
    { join_conversation: { id: '1', conversation_id: 'g1' } },
  ],
  inbox_timelines: { trusted: { status: 'AT_END', min_entry_id: '700' } },
} };

test('x: conversations, the owner left out, unread when a newer event than the last read', () => {
  const got = x.conversations(XINBOX, '1');
  assert.deepEqual(got[0], { id: '1-2', url: 'https://x.com/messages/1-2', title: '', last: new Date(T + 3000).toISOString(), unread: 1,
    people: [{ urn: '2', name: 'Ada Sample', url: 'https://x.com/ada', headline: '@ada' }] });
  assert.equal(got[1].title, 'Project');
  assert.equal(got[1].unread, 0);
  assert.deepEqual(got[1].people.map((p) => p.name), ['Ada Sample', 'Bob']);
});

test('x: messages, from whom and whether the owner wrote them; what is no message is left out', () => {
  const got = x.messages(XINBOX, '1');
  assert.deepEqual(got.map((m) => [m.id, m.text, m.me, m.from.name]), [['900', 'Hello there', false, 'Ada Sample'], ['899', 'Hi Ada', true, 'Owner']]);
  assert.equal(got[0].conversation, '1-2');
});

test('x: errors tell a sign-out, a push back and the network apart', () => {
  assert.equal(x.trouble({ status: 401 }).kind, 'signedout');
  assert.equal(x.trouble({ status: 429 }).kind, 'pushback');
  assert.equal(x.trouble({ status: 403, text: '{"errors":[{"code":326}]}' }).kind, 'pushback');
  assert.equal(x.trouble({ status: 0, error: 'down' }).kind, 'offline');
  assert.equal(x.trouble({ status: 200, url: 'https://x.com/i/api/1.1/dm/inbox_initial_state.json' }), null);
});

const IGINBOX = {
  viewer: { pk: 100, username: 'owner', full_name: 'Owner' },
  inbox: { has_older: false, oldest_cursor: null, threads: [
    { thread_id: '340282', thread_title: 'ada', is_group: false, last_activity_at: (T + 5000) * 1000, read_state: 1,
      users: [{ pk: 200, pk_id: '200', username: 'ada', full_name: 'Ada Sample' }],
      items: [{ item_id: 'a1', user_id: 200, timestamp: String((T + 5000) * 1000), item_type: 'text', text: 'Hey' }] },
    { thread_id: '999', thread_title: 'Team', is_group: true, last_activity_at: String((T + 1000) * 1000), read_state: 0,
      users: [{ pk: 200, username: 'ada', full_name: 'Ada Sample' }, { pk: 300, username: 'bob', full_name: '' }], items: [] },
  ] },
};

test('instagram: the owner, and conversations by thread with their people', () => {
  assert.deepEqual(ig.viewer(IGINBOX), { urn: '100', name: 'Owner', url: 'https://www.instagram.com/owner/', headline: '@owner' });
  const got = ig.conversations(IGINBOX, '100');
  assert.deepEqual(got[0], { id: '340282', url: 'https://www.instagram.com/direct/t/340282/', title: '', last: new Date(T + 5000).toISOString(), unread: 1,
    people: [{ urn: '200', name: 'Ada Sample', url: 'https://www.instagram.com/ada/', headline: '@ada' }] });
  assert.equal(got[1].title, 'Team');
  assert.deepEqual(got[1].people.map((p) => p.name), ['Ada Sample', 'bob']);
});

test('instagram: a thread\'s messages, a photo said as what it is, the owner\'s own marked', () => {
  const thread = { thread: { users: [{ pk: 200, username: 'ada', full_name: 'Ada Sample' }], items: [
    { item_id: 'a2', user_id: 100, timestamp: String((T + 6000) * 1000), item_type: 'text', text: 'Hi!' },
    { item_id: 'a3', user_id: 200, timestamp: String((T + 7000) * 1000), item_type: 'media_share' },
    { item_id: 'a4', user_id: 200, timestamp: String((T + 8000) * 1000), item_type: 'link', link: { text: 'see https://example.com' } },
  ] } };
  const got = ig.messages(thread, '340282', '100');
  assert.deepEqual(got.map((m) => [m.id, m.text, m.me, m.from.name]),
    [['a2', 'Hi!', true, ''], ['a3', '[media share]', false, 'Ada Sample'], ['a4', 'see https://example.com', false, 'Ada Sample']]);
  assert.equal(got[0].date, new Date(T + 6000).toISOString());
});

test('instagram: errors tell a sign-out, a check and a push back apart', () => {
  assert.equal(ig.trouble({ status: 200, url: 'https://www.instagram.com/accounts/login/?next=' }).kind, 'signedout');
  assert.equal(ig.trouble({ status: 400, text: '{"message":"checkpoint_required"}' }).kind, 'pushback');
  assert.equal(ig.trouble({ status: 429 }).kind, 'pushback');
  assert.equal(ig.trouble({ status: 200, url: 'https://www.instagram.com/api/v1/direct_v2/inbox/' }), null);
});

test('facebook: signed in to by its cookie, and nothing to read', () => {
  assert.equal(facebook.cookie, 'c_user');
  assert.equal(facebook.read, undefined);
});
