/* The WhatsApp reader's shaping of WhatsApp Desktop's rows (desktop/readers/whatsapp.js): no database needed. */
'use strict';
const test = require('node:test');
const assert = require('node:assert');
const wa = require('../../desktop/readers/whatsapp.js');

const DAY = 788918400;   /* 2026-01-01, in seconds since 2001-01-01 */

test('chats: a person by number, a group with no one, the status feed left out', () => {
  const got = wa.conversations([
    { ZCONTACTJID: '33612345678@s.whatsapp.net', ZPARTNERNAME: 'Jean', ZUNREADCOUNT: 2, ZLASTMESSAGEDATE: DAY },
    { ZCONTACTJID: '1203630@g.us', ZPARTNERNAME: 'Team', ZUNREADCOUNT: -1, ZLASTMESSAGEDATE: DAY },
    { ZCONTACTJID: 'status@broadcast', ZLASTMESSAGEDATE: DAY },
  ]);
  assert.strictEqual(got.length, 2);
  assert.strictEqual(got[0].last, '2026-01-01T00:00:00.000Z');
  assert.deepStrictEqual(got[0].people[0], { urn: '+33612345678', name: 'Jean', url: '', headline: '' });
  assert.strictEqual(got[0].url, 'whatsapp://send?phone=33612345678');
  assert.deepStrictEqual([got[1].people, got[1].unread, got[1].url], [[], 0, '']);
});

test('messages: text, media named, group writers, events and empties left out', () => {
  const got = wa.messages([
    { Z_PK: 1, ZSTANZAID: 'A', chat: '33612345678@s.whatsapp.net', partner: 'Jean', ZTEXT: 'Salut', ZMESSAGETYPE: 0, ZISFROMME: 0, ZMESSAGEDATE: DAY },
    { Z_PK: 2, ZSTANZAID: 'B', chat: '33612345678@s.whatsapp.net', ZTEXT: null, ZMESSAGETYPE: 1, ZISFROMME: 1, ZMESSAGEDATE: DAY + 60 },
    { Z_PK: 3, ZSTANZAID: 'C', chat: '1203630@g.us', member: '447700900123@s.whatsapp.net', membername: 'Ann', ZTEXT: 'Hi all', ZMESSAGETYPE: 0, ZMESSAGEDATE: DAY },
    { Z_PK: 4, chat: '1203630@g.us', ZTEXT: null, ZMESSAGETYPE: 6, ZMESSAGEDATE: DAY },
    { Z_PK: 5, chat: '1203630@g.us', ZTEXT: '  ', ZMESSAGETYPE: 0, ZMESSAGEDATE: DAY },
  ]);
  assert.deepStrictEqual(got.map((m) => m.id), ['33612345678@s.whatsapp.net/A', '33612345678@s.whatsapp.net/B', '1203630@g.us/C']);
  assert.strictEqual(got[0].from.urn, '+33612345678');
  assert.deepStrictEqual([got[1].me, got[1].text], [true, '[a photo]']);
  assert.deepStrictEqual([got[2].from.name, got[2].from.urn, got[2].conversation], ['Ann', '+447700900123', '1203630@g.us']);
});

test('a number only for a phone\'s chat', () => {
  assert.strictEqual(wa.number('33612345678@s.whatsapp.net'), '+33612345678');
  assert.strictEqual(wa.number('1203630@g.us'), '');
  assert.strictEqual(wa.number('98765@lid'), '');
});
