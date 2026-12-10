/* The web app's surfaces (swim/web/a2ui.js): the card it leaves for A2UI's renderer to fill, what a click says to
   the agent, and a reply still being written. The renderer itself (vendor/a2ui.js) needs a browser: not run here. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const web = path.join(__dirname, '..', '..', 'swim', 'web');
const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const page = {
  esc, S: { dark: false }, md: (s) => (s.includes('\n\n') ? s.split('\n\n').map((x) => `<p>${esc(x)}</p>`).join('') : `<p>${esc(s)}</p>`),
  bkey: (t, m) => `${t.id}:${m.id}`, live: (t, i) => i === t.messages.length - 1 && !t.running,
  MutationObserver: class { observe() {} }, document: { documentElement: {} },
  callWord: (t, q) => (q.q.includes('heard') ? { guess: 'Lambi', html: '<blockquote>…</blockquote>' } : null),
  chartNum: (v) => { const n = Number(String(v).replace(/[\s%$€£]/g, '')); return Number.isFinite(n) ? n : null; },
  A2UI: { basicCatalog: { id: 'basic' } },
};
vm.createContext(page);
vm.runInContext(fs.readFileSync(path.join(web, 'a2ui.js'), 'utf8') + '\nthis.questionsLook = questionsLook;\nthis.fns = { surfaceCard, surfaceSlot, surfaceText, surfaceDraft, surfaceMd, surfaceWire, compareData, SURFACE_OF };', page);
const { surfaceCard, surfaceSlot, surfaceText, surfaceDraft, surfaceMd, surfaceWire, compareData, SURFACE_OF } = page.fns;
const plain = (x) => JSON.parse(JSON.stringify(x));

test('a click says the action\'s words, its name and each value it carries', () => {
  assert.equal(surfaceText({ name: 'send_quote', userMessage: 'Send the quote', context: { client: 'Globex', amount: 1500, terms: ['30'] } }),
    'Send the quote\n`send_quote`:\n- client: Globex\n- amount: 1500\n- terms: ["30"]');
  assert.equal(surfaceText({ name: 'skip', context: {} }), '`skip`');
});

test('the card is left empty for the renderer while it is the last word, and answers nothing after', () => {
  const m = { id: 'm1', who: 'Main', surfaces: [{ messages: [], asks: true }, { error: 'Unknown <component>', source: 'root = Nope()' }] };
  const t = { id: 't', messages: [m] };
  const on = surfaceCard(t, m, m.surfaces[0], 0, 0);
  assert.match(on, /data-surface="t:m1:0"/);
  assert.doesNotMatch(on, /inert/);
  t.messages.push({ id: 'm2', role: 'user' });
  assert.match(surfaceCard(t, m, m.surfaces[0], 0, 0), /class="block surface  past"[^>]* inert><div class="slot" data-surface="t:m1:0"><\/div><\/div>/);
  const bad = surfaceCard(t, m, m.surfaces[1], 1, 0);
  assert.match(bad, /Unknown &lt;component&gt;/);
  assert.doesNotMatch(bad, /data-surface/);
});

test('a reply being written does not show the text a surface is made of', () => {
  assert.equal(surfaceDraft('Here.\n<a2ui>\nroot = Te'), 'Here.\n\n*Drawing a surface…*\n');
  assert.equal(surfaceDraft('A.\n```\n<a2ui>\nroot = T()\n</a2ui>\n```\nB'), 'A.\n\n*Drawing a surface…*\n\nB');
  assert.equal(surfaceDraft('The tags `<a2ui>` and `</a2ui>` in a sentence.'), 'The tags `<a2ui>` and `</a2ui>` in a sentence.');
});

test('one plain line stays a line; more is drawn as a reply', () => {
  assert.equal(surfaceMd('Send the quote'), 'Send the quote');
  assert.equal(surfaceMd('One.\n\nTwo.'), '<p>One.</p><p>Two.</p>');
});

test('a component\'s own keys are handed to the renderer as it reads them, and the message is left as written', () => {
  const checks = [{ condition: { '@call': 'required', args: { value: { '@path': '/a' } } }, message: 'Required.' }];
  const sent = [{ version: '1.0', createSurface: { surfaceId: 'main', components: [{ id: 'root', component: 'TextField', label: 'A', value: { '@path': '/a' }, '@checks': checks }] } }];
  const drawn = surfaceWire(sent)[0].createSurface.components[0];
  assert.deepEqual(JSON.parse(JSON.stringify(drawn)), { id: 'root', component: 'TextField', label: 'A', value: { '@path': '/a' }, checks });
  assert.ok('@checks' in sent[0].createSurface.components[0]);
});

test('questions are a surface: options to pick, a field for another answer, tabs when several, one button', () => {
  const m = { id: 'm1', questions: [
    { q: 'Where?', many: false, options: [{ label: 'Files', note: 'readable', recommended: true }, { label: 'SQLite' }] },
    { q: 'Which systems?', many: true, options: [{ label: 'macOS' }, { label: 'Linux' }] },
    { q: 'What was heard?', many: false, options: [{ label: 'Lambi' }, { label: 'Lambda' }] }] };
  const made = plain(SURFACE_OF.questions.messages({}, m))[0].createSurface, by = Object.fromEntries(made.components.map((c) => [c.id, c]));
  assert.equal(made.catalogId, 'basic');
  assert.deepEqual(by.root.children, ['all', 'send']);
  assert.deepEqual(by.all.tabs.map((x) => x.child), ['q0', 'q1', 'q2']);
  assert.deepEqual(by.q0_pick.options, [{ value: '0', label: 'Files (recommended): readable' }, { value: '1', label: 'SQLite' }]);
  assert.equal(by.q0_pick.variant, 'mutuallyExclusive');
  assert.equal(by.q1_pick.variant, 'multipleSelection');
  assert.deepEqual(by.q1_pick.value, { '@path': '/picked/q1' });
  assert.equal(made.dataModel.typed.q2, 'Lambi');   /* the word of a call, to correct in place */
  const said = (context) => SURFACE_OF.questions.said({}, m, { name: 'answer', context });
  assert.equal(said({ picked0: ['1'], typed0: '', picked1: ['0', '1'], typed1: 'BSD', picked2: [], typed2: 'Lambi' }),
    '- Where? **SQLite**\n- Which systems? **macOS, Linux, BSD**\n- What was heard? **No answer**');
  assert.equal(said({ picked2: ['1'], typed2: 'Lambi' }).split('\n')[2], '- What was heard? **Lambda**');
  assert.equal(said({ typed2: 'Lamby' }).split('\n')[2], '- What was heard? **Lamby**');
  assert.equal(said({ picked0: [], typed0: ' ', typed2: 'Lambi' }), '');   /* nothing answered: nothing sent */
  /* the button skips a question left blank, moves on from one answered, and sends from the last; a tab answered says so */
  assert.equal(made.dataModel.word, 'Skip');
  assert.deepEqual(made.dataModel.titles, ['Question 1', 'Question 2', 'Question 3']);
  assert.deepEqual(by.all.tabs[0].title, { '@path': '/titles/0' });
  const look = (data, at) => plain(page.questionsLook({}, m, data, at));
  assert.deepEqual(look({ picked: { q0: [] }, typed: { q0: 'Both', q2: 'Lambi' } }, 0), { word: 'Next', titles: ['Question 1 ✓', 'Question 2', 'Question 3'] });
  assert.equal(look({ picked: { q1: [] }, typed: {} }, 1).word, 'Skip');
  assert.equal(look({ picked: {}, typed: {} }, 2).word, 'Send answers');
  const one = plain(SURFACE_OF.questions.messages({}, { questions: [{ q: 'Why?', options: [] }] }))[0].createSurface.components;
  assert.deepEqual(one.find((c) => c.id === 'root').children, ['q0', 'send']);
  assert.ok(!one.some((c) => c.component === 'Tabs' || c.component === 'ChoicePicker'));
});

test('a comparison is a surface: rows from its data, sorted by a heading, an option chosen by its name', () => {
  const c = { title: 'Hosting', head: ['Option', 'Price'], rows: [{ cells: ['Hetzner', '4.50 €'], recommended: true }, { cells: ['DO', '12 $'] }, { cells: ['Fly', '0 $'] }] };
  const m = { id: 'm1', compare: c }, made = plain(SURFACE_OF.compare.messages({}, m, 'k'))[0].createSurface;
  assert.deepEqual(made.dataModel.rows[0], { name: 'Hetzner', c0: 'Hetzner (recommended)', c1: '4.50 €' });
  assert.deepEqual(made.components.find((x) => x.id === 'rows').children, { path: '/rows', componentId: 'row' });
  assert.deepEqual(plain(compareData(c, { col: 1, down: false })).rows.map((r) => r.name), ['Fly', 'Hetzner', 'DO']);
  assert.deepEqual(plain(compareData(c, { col: 0, down: true })).head, ['Option ↓', 'Price']);
  assert.equal(SURFACE_OF.compare.said({}, m, { name: 'choose', context: { name: 'Fly' } }, 'k'), 'I choose **Fly** (Hosting).');
});

test('the renderer is built, and loaded only when a surface shows', () => {
  assert.ok(fs.statSync(path.join(web, 'vendor', 'a2ui.js')).size > 100000);
  assert.ok(fs.existsSync(path.join(web, 'vendor', 'LICENSE-a2ui')));
  assert.doesNotMatch(fs.readFileSync(path.join(web, 'index.html'), 'utf8'), /vendor\/a2ui\.js/);
});
