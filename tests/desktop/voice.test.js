'use strict';
/* The follow-up queue of a voice session (swim/web/voice.js): what comes back while the owner talks of something else
   waits for a lull. The helpers that need no page. */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '../../swim/web/voice.js'), 'utf8').split('class VoiceSession')[0];
const T = new Function(`${src.replace("'use strict';", '')}; return { voiceNext, voiceFollowText, voiceTrack, voiceWrong, VOICE_LULL, VOICE_SOON, VOICE_GAP, VOICE_STALE, VOICE_DEAF };`)();
const NOW = 1000000;
const done = { key: 'kestrel/t1', who: 'Kestrely', project: 'Kestrel', title: 'Pricing page', state: 'done', text: 'Three tiers.' };
const needs = { key: 'swim/t2', who: 'Swimmy', project: 'Swim', title: 'Login bug', state: 'waiting', text: 'Which browser?', soon: true };

test('a follow-up waits for a lull: nobody spoke for a while, and the voice is not speaking', () => {
  assert.strictEqual(T.voiceNext([], NOW, { state: 'listening' }), null);
  assert.strictEqual(T.voiceNext([done], NOW, { state: 'speaking' }), null);
  assert.strictEqual(T.voiceNext([done], NOW, { state: 'listening', spokeAt: NOW - 1000 }), null);          // the owner is talking
  assert.strictEqual(T.voiceNext([done], NOW, { state: 'listening', spokeAt: NOW - 60000, saidAt: NOW - 3000 }), null);   // the voice just answered
  assert.strictEqual(T.voiceNext([done], NOW, { state: 'listening', spokeAt: NOW - T.VOICE_LULL, saidAt: NOW - 9000 }), done);
});
test('what should not wait goes first, at a shorter pause; two never come in a row', () => {
  const s = { state: 'listening', spokeAt: NOW - T.VOICE_SOON - 500 };
  assert.strictEqual(T.voiceNext([done, needs], NOW, s), needs);
  assert.strictEqual(T.voiceNext([done], NOW, s), null);
  assert.strictEqual(T.voiceNext([done, needs], NOW, { ...s, gaveAt: NOW - T.VOICE_GAP + 1 }), null);
});
test('a follow-up says who it is from, by name, and who else waits', () => {
  const text = T.voiceFollowText(done, [needs]);
  assert.ok(text.startsWith('Follow-up. Kestrely (project Kestrel) is done, on "Pricing page": Three tiers.'));
  assert.ok(text.includes('Also waiting, for after: Swimmy on "Login bug".'));
  assert.ok(!/\bMain\b/.test(text));
  assert.strictEqual(T.voiceFollowText({ who: 'Zero', title: 'Chat', state: 'reply', text: 'Hi.' }), 'Follow-up. Zero replied, on "Chat": Hi.');
});
test('a thread followed joins the queue when it comes back, and is replaced when it moves again', () => {
  const sigs = {}, f = (state, last, text = '') => [{ key: 'kestrel/t1', agent: 'Kestrely', project: 'Kestrel', title: 'Pricing page', state, last, text }];
  let q = T.voiceTrack([], sigs, f('done', 2, 'Old.'), true);
  assert.deepStrictEqual(q, []);                                   // there when the session opened: not told again
  q = T.voiceTrack(q, sigs, f('working', 2));
  assert.deepStrictEqual(q, []);
  q = T.voiceTrack(q, sigs, f('done', 4, 'Three tiers.'));
  assert.deepStrictEqual(q.map((x) => [x.who, x.state, x.text, x.soon]), [['Kestrely', 'done', 'Three tiers.', false]]);
  assert.strictEqual(T.voiceTrack(q, sigs, f('done', 4, 'Three tiers.')).length, 1);   // nothing moved: not queued twice
  assert.deepStrictEqual(T.voiceTrack(q, sigs, f('working', 4)), []);                  // at work again: what waited is stale
  q = T.voiceTrack([], sigs, f('waiting', 6, 'Which one?'));
  assert.strictEqual(q[0].soon, true);
});
test('a new session opens with what came back while the owner was away, once', () => {
  const f = (more) => [{ key: 'kestrel/t1', agent: 'Kestrely', project: 'Kestrel', title: 'Pricing page', state: 'done', last: 4, text: 'Three tiers.', told: 'working:2', unread: true, ...more }];
  const q = T.voiceTrack([], {}, f(), true);
  assert.deepStrictEqual(q.map((x) => [x.sig, x.away]), [['done:4', true]]);
  assert.ok(T.voiceFollowText(q[0]).startsWith('Follow-up from while the owner was away. Kestrely (project Kestrel) is done'));
  assert.deepStrictEqual(T.voiceTrack([], {}, f({ told: 'done:4' }), true), []);       // an earlier session told it
  assert.deepStrictEqual(T.voiceTrack([], {}, f({ unread: false }), true), []);         // read on screen since
  assert.strictEqual(T.voiceTrack([], {}, f({ unread: false, state: 'waiting' }), true).length, 1);   // still needs the owner
  const sigs = {};
  T.voiceTrack([], sigs, f({ unread: false }), true);
  assert.deepStrictEqual(T.voiceTrack([], sigs, f({ unread: false })), []);             // and not queued later in the session
});

test('a session that went quiet while the phone was locked says what it lost', () => {
  const fine = { state: 'listening', muted: false, frameAt: NOW - 100, hiddenFor: 0, ws: 1, mic: 'live', micMuted: false, ctx: ['running', 'running'] };
  assert.deepStrictEqual(T.voiceWrong(fine, NOW), []);
  assert.deepStrictEqual(T.voiceWrong({ ...fine, state: 'closed', ws: 3 }, NOW), []);   // hung up: nothing to pick up
  assert.deepStrictEqual(T.voiceWrong({ ...fine, hiddenFor: T.VOICE_STALE }, NOW), ['away']);
  assert.deepStrictEqual(T.voiceWrong({ ...fine, ws: 3 }, NOW), ['link']);
  assert.deepStrictEqual(T.voiceWrong({ ...fine, mic: 'ended' }, NOW), ['mic']);
  assert.deepStrictEqual(T.voiceWrong({ ...fine, micMuted: true }, NOW), ['mic']);   // iOS mutes the track when the screen locks
  assert.deepStrictEqual(T.voiceWrong({ ...fine, ctx: ['interrupted', 'running'] }, NOW), ['sound']);
  assert.deepStrictEqual(T.voiceWrong({ ...fine, frameAt: NOW - T.VOICE_DEAF }, NOW), ['deaf']);
  assert.deepStrictEqual(T.voiceWrong({ ...fine, frameAt: NOW - T.VOICE_DEAF, muted: true }, NOW), []);
});

test('a thread followed from now on (a call posted into it) is not news for what it already held', () => {
  const sigs = {};
  const was = { key: 'ac/t1', agent: 'Acmey', project: 'Acme', title: 'Contract', state: 'done', last: 4, text: 'Drafted.', told: 'done:4' };
  assert.deepStrictEqual(T.voiceTrack([], sigs, [was], false), []);
  const back = T.voiceTrack([], sigs, [{ ...was, last: 7, text: 'Clause added.' }], false);
  assert.strictEqual(back.length, 1);
  assert.strictEqual(back[0].text, 'Clause added.');
});
