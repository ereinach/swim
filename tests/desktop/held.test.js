/* Held answers (swim/web/held.js): a reply's decision cards wait for each other, and the last answer sends them all. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const store = {};
const page = {
  esc: (s) => String(s ?? ''), md: (s) => `<p>${s}</p>`, bkey: (t, m) => `${t.id}:${m.id}`,
  live: (t, i) => i === t.messages.length - 1 && !t.running,
  localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  document: { addEventListener() {} }, S: {},
};
vm.createContext(page);
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', '..', 'swim', 'web', 'held.js'), 'utf8')
  + '\nthis.fns = { decisionsOf, heldJoin, heldOpen, heldGet, heldPut, heldWith, heldClear, heldReply, decideCard };', page);
const { decisionsOf, heldJoin, heldOpen, heldGet, heldPut, heldWith, heldClear, heldReply, decideCard } = page.fns;

const reply = { id: 2, role: 'agent', tradeoff: { options: [] }, questions: [{ q: 'Which?' }], checks: [{ ok: true }],
  surfaces: [{ messages: [] }, { error: 'bad' }] };
const thread = () => ({ id: 't1', running: false, messages: [{ id: 1, role: 'user', text: 'hi' }, reply] });

test('a reply\'s decision cards are its questions, tradeoff… and each surface drawn, not its checks', () => {
  assert.deepEqual([...decisionsOf(reply)], ['questions', 'tradeoff', '0']);
  assert.deepEqual([...decisionsOf({ checks: [], later: [] })], []);
});

test('answers wait until every card is answered, then go as one message in the cards\' order', () => {
  const held = { tradeoff: 'I choose **A**.' };
  assert.deepEqual([...heldOpen(reply, held)], ['questions', '0']);
  held['0'] = '`pick`'; held.questions = 'Which? Both';
  assert.deepEqual([...heldOpen(reply, held)], []);
  assert.equal(heldJoin(reply, held), 'Which? Both\n\nI choose **A**.\n\n`pick`');
});

test('a typed message takes what is held along, before it, and sending clears it', () => {
  const t = thread();
  heldPut(t, reply, { tradeoff: 'I choose **A**.' });
  assert.equal(heldWith(t, 'and the rest as you see fit'), 'I choose **A**.\n\nand the rest as you see fit');
  heldClear(t);
  assert.deepEqual({ ...heldGet(t, reply) }, {});
  assert.equal(heldWith(t, 'plain'), 'plain');
});

test('only the last reply at rest holds answers', () => {
  const t = thread();
  assert.equal(heldReply(t), reply);
  assert.equal(heldReply({ ...t, running: true }), null);
  assert.equal(heldReply({ ...t, messages: [...t.messages, { id: 3, role: 'user', text: 'x' }] }), null);
  assert.equal(heldWith(null, 'x'), 'x');
});

test('a held card shows the answer with Send now and Change it, else the card itself', () => {
  const t = thread();
  heldPut(t, reply, { tradeoff: 'I choose **A**.' });
  const html = decideCard(t, reply, 1, 'tradeoff', () => 'CARD');
  assert.match(html, /I choose \*\*A\*\*/);
  assert.match(html, /waits for the other 2 cards/);
  assert.match(html, /data-heldsend/);
  assert.match(html, /data-heldundo="tradeoff"/);
  assert.equal(decideCard(t, reply, 1, 'questions', () => 'CARD'), 'CARD');
  assert.equal(decideCard({ ...t, running: true }, reply, 1, 'tradeoff', () => 'CARD'), 'CARD');
  heldClear(t);
});
