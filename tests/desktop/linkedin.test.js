/* The LinkedIn reader's pure parts (desktop/readers/linkedin.js): what it makes of LinkedIn's answers, and the
   addresses it asks. Run with `node --test tests/desktop/`, or by `uv run pytest` (tests/test_desktop.py). */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const reader = require('../../desktop/readers/linkedin');

const fixture = (name) => require(path.join(__dirname, '..', 'fixtures', 'linkedin', name));
const ME = 'urn:li:fsd_profile:ACoAAme0000000000000000000000000000000';
const ADA = 'urn:li:fsd_profile:ACoAAada';
const CONV = `urn:li:msg_conversation:(${ME},2-one==)`;
const at = (ms) => new Date(1794000000000 + ms).toISOString();

test('conversations: one per conversation with activity, the owner left out of its people', () => {
  const got = reader.conversations(fixture('conversations.json'), ME);
  assert.deepEqual(got.map((c) => c.id), ['one', 'group', 'page'].map((t) => `urn:li:msg_conversation:(${ME},2-${t}==)`));
  assert.deepEqual(got[0], {
    id: CONV, url: 'https://www.linkedin.com/messaging/thread/2-one==/', title: '', last: at(3000), unread: 2, category: 'PRIMARY_INBOX',
    people: [{ urn: ADA, name: 'Ada Sample', url: 'https://www.linkedin.com/in/ada-sample', headline: 'Engineer at Example' }],
  });
});

test('conversations: a group keeps its title and everyone else in it', () => {
  const group = reader.conversations(fixture('conversations.json'), ME)[1];
  assert.equal(group.title, 'Project chat');
  assert.deepEqual(group.people.map((p) => p.name), ['Ada Sample', 'Bob Specimen']);
});

test('conversations: a page is named, and a missing address is made from the thread id', () => {
  const page = reader.conversations(fixture('conversations.json'), ME)[2];
  assert.deepEqual(page.people, [{ urn: 'urn:li:fsd_company:1000', name: 'Example Co', url: '', headline: '' }]);
  assert.equal(page.url, 'https://www.linkedin.com/messaging/thread/2-page==/');
});

test('messages: who wrote each, when, and which are the owner\'s', () => {
  const got = reader.messages(fixture('messages.json'), CONV, ME);
  assert.deepEqual(got.map((m) => [m.date, m.from.name, m.text, m.me]), [
    [at(1000), 'Ada Sample', 'Hello, are you free on Thursday?', false],
    [at(2000), 'Owner Example', 'Yes, 10 works.', true],
    [at(3000), 'Ada Sample', '', false],   /* no text (an attachment), still a message; the one never delivered is left out */
  ]);
  assert.ok(got.every((m) => m.conversation === CONV && m.id.startsWith('urn:li:msg_message:')));
  assert.equal(got[0].from.urn, ADA);
});

test('messages: an answer with its objects nested in place reads the same', () => {
  const got = reader.messages(fixture('messages-nested.json'), CONV, ME);
  assert.deepEqual(got.map((m) => [m.from.name, m.text, m.me]), [['Bob Specimen', 'Nested hello', false], ['Owner Example', 'Nested reply', true]]);
});

test('an answer with nothing in it gives nothing', () => {
  assert.deepEqual(reader.conversations({ data: {}, included: [] }, ME), []);
  assert.deepEqual(reader.messages({}, CONV, ME), []);
});

test('urn: encoded with its brackets, which LinkedIn refuses bare (400)', () => {
  assert.equal(reader.urn(CONV), 'urn%3Ali%3Amsg_conversation%3A%28urn%3Ali%3Afsd_profile%3AACoAAme0000000000000000000000000000000%2C2-one%3D%3D%29');
  assert.equal(decodeURIComponent(reader.urn(CONV)), CONV);
});

test('query: the address of a query, its variables in brackets', () => {
  assert.equal(reader.query('messengerMessages.abc', `conversationUrn:${reader.urn(ADA)}`),
    'https://www.linkedin.com/voyager/api/voyagerMessagingGraphQL/graphql?queryId=messengerMessages.abc&variables=(conversationUrn:urn%3Ali%3Afsd_profile%3AACoAAada)');
});
