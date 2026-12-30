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

const IGINBOX = { get_slide_mailbox_for_iris_subscription: {
  threads_by_folder: { edges: [
    { node: { as_ig_direct_thread: { id: '340282', thread_title: 'ada', is_group: false, last_activity_timestamp_ms: String(T + 5000), marked_as_unread: false,
      viewer: { id: '100', username: 'owner', full_name: 'Owner', interop_messaging_user_fbid: '9100' },
      slide_read_receipts: [{ participant_fbid: '9100', watermark_timestamp_ms: String(T + 1000) }],
      users: [{ id: '200', username: 'ada', full_name: 'Ada Sample', interop_messaging_user_fbid: '9200' }] } } },
    { node: { as_ig_direct_thread: { id: '999', thread_title: 'Team', is_group: true, last_activity_timestamp_ms: T + 1000,
      slide_read_receipts: [{ participant_fbid: '9100', watermark_timestamp_ms: String(T + 1000) }],
      users: [{ id: '200', username: 'ada', full_name: 'Ada Sample' }, { id: '300', username: 'bob', full_name: '' }] } } },
  ] },
  pinned_threads_v2: [{ as_ig_direct_thread: { id: '340282', last_activity_timestamp_ms: String(T + 5000) } }],
} };

test('instagram: the owner, and conversations by thread with their people, a pinned one once', () => {
  const me = ig.viewer(IGINBOX, { viewer: { username: 'owner' } }, '100');
  assert.deepEqual(me, { urn: '100', name: 'Owner', url: 'https://www.instagram.com/owner/', headline: '@owner', sends: '9100' });
  const got = ig.conversations(IGINBOX, me);
  assert.equal(got.length, 2);
  const { users, ...first } = got[0];
  assert.deepEqual(first, { id: '340282', url: 'https://www.instagram.com/direct/t/340282/', title: '', last: new Date(T + 5000).toISOString(), unread: 1,
    people: [{ urn: '200', name: 'Ada Sample', url: 'https://www.instagram.com/ada/', headline: '@ada' }] });
  assert.equal(got[1].title, 'Team');
  assert.equal(got[1].unread, 0);
  assert.deepEqual(got[1].people.map((p) => p.name), ['Ada Sample', 'bob']);
});

test('instagram: a thread\'s messages oldest first, a post said as what it is, the owner\'s own marked', () => {
  const me = { urn: '100', sends: '9100' };
  const users = [{ id: '200', username: 'ada', full_name: 'Ada Sample', interop_messaging_user_fbid: '9200' }];
  const thread = { slide_messages: { edges: [
    { node: { message_id: 'a4', sender_fbid: '9200', timestamp_ms: String(T + 8000), content: { __typename: 'SlideMessageXMAContent', xma: { target_url: 'https://example.com' } } } },
    { node: { message_id: 'a3', sender_fbid: '9200', timestamp_ms: String(T + 7000), content: { __typename: 'SlideMessageImageContent' } } },
    { node: { message_id: 'a2', sender_fbid: '9100', timestamp_ms: String(T + 6000), text_body: 'Hi!', content: { __typename: 'SlideMessageTextContent' } } },
  ] } };
  const got = ig.messages(thread, '340282', me, users);
  assert.deepEqual(got.map((m) => [m.id, m.text, m.me, m.from.name]),
    [['a2', 'Hi!', true, ''], ['a3', '[image]', false, 'Ada Sample'], ['a4', 'https://example.com', false, 'Ada Sample']]);
  assert.equal(got[0].date, new Date(T + 6000).toISOString());
});

test('instagram: the Messages page\'s settings, read from its HTML', () => {
  const html = '<script src="https://static.cdninstagram.com/rsrc.php/v4/a.js?x=1&amp;y=2" async></script>'
    + '["DTSGInitData",[],{"token":"dt:1","async_get_token":"x"},258],["LSD",[],{"token":"ls}d"},323],'
    + '["CurrentUserInitialData",[],{"APP_ID":"1217981644879628","IG_USER_EIMU":"9100"},270],'
    + '["PolarisViewer",[],{"data":{"username":"owner","fbid":"1"}},1]';
  const got = ig.settings(html);
  assert.equal(got.dtsg, 'dt:1');
  assert.equal(got.lsd, 'ls}d');
  assert.equal(got.app, '1217981644879628');
  assert.equal(got.eimu, '9100');
  assert.equal(got.viewer.username, 'owner');
  assert.deepEqual(got.scripts, ['https://static.cdninstagram.com/rsrc.php/v4/a.js?x=1&y=2']);
  assert.equal(ig.settings('<html>not signed in</html>').viewer, null);
});

test('instagram: a query\'s number, found in a script of the page', () => {
  assert.equal(ig.docIn('__d("PolarisDirectInboxQuery_instagramRelayOperation",[],(function(a,b,c,d,e,f){e.exports="123456789012"}),null);', 'PolarisDirectInboxQuery'), '123456789012');
  assert.equal(ig.docIn('params:{id:"987654321098",metadata:{},name:"IGDThreadDetailQuery",operationKind:"query"}', 'IGDThreadDetailQuery'), '987654321098');
  assert.equal(ig.docIn('nothing here', 'IGDThreadDetailQuery'), '');
});

test('instagram: a graphql answer, its data or what went wrong', () => {
  assert.deepEqual(ig.answer('for (;;);{"data":{"a":1}}'), { a: 1 });
  assert.equal((() => { try { ig.answer('{"error":1357001}'); } catch (e) { return e.kind; } })(), '');   /* the page opened signed in: no sign-out */
  assert.equal((() => { try { ig.answer('{"errors":[{"code":1675004}]}'); } catch (e) { return e.kind; } })(), 'pushback');
  assert.equal((() => { try { ig.answer('{"errors":[{"message":"bad doc"}]}'); } catch (e) { return e.kind; } })(), 'refused');
  assert.match(ig.otid(), /^\d{18,}$/);
});

test('instagram: errors tell a sign-out, a check and a push back apart', () => {
  assert.equal(ig.trouble({ status: 200, url: 'https://www.instagram.com/accounts/login/?next=' }).kind, 'signedout');
  assert.equal(ig.trouble({ status: 400, text: '{"message":"checkpoint_required"}' }).kind, 'pushback');
  assert.equal(ig.trouble({ status: 429 }).kind, 'pushback');
  assert.equal(ig.trouble({ status: 200, url: 'https://www.instagram.com/api/graphql' }), null);
});

test('facebook: signed in to by its cookie, and read (Messenger, tests/desktop/facebook.test.js)', () => {
  assert.equal(facebook.cookie, 'c_user');
  assert.equal(typeof facebook.read, 'function');
});

test('instagram: a query posted as the Messages page posts it', () => {
  const f = ig.form({ page: { dtsg: 'ab', lsd: 'L', eimu: '1784' }, me: { urn: '42' }, state: {} }, 'PolarisDirectInboxQuery', { a: 1 });
  assert.equal(f.av, '1784');
  assert.equal(f.__user, '0');
  assert.equal(f.jazoest, '2' + (97 + 98));
  assert.equal(f.variables, '{"a":1}');
  assert.ok(f.doc_id);
  assert.equal(ig.form({ page: { dtsg: '', lsd: '' }, me: { urn: '42' }, state: {} }, 'x', {}).av, '42');
});
