/* The pilot's parts that need no page (desktop/pilot.js): what counts as a final step, and what a command does
   to a pane, here a stand-in for Electron's webContents. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const pilot = require('../../desktop/pilot');

/* A pane that records what it was asked, and answers the page's scripts with `answers`, in order. */
function pane(answers = [], url = 'https://portal.example/form') {
  const wc = { asked: [], keys: [], loaded: [], url,
    getURL: () => wc.url, isLoading: () => false,
    loadURL: async (u) => { wc.loaded.push(u); wc.url = u; },
    executeJavaScript: async (src) => { wc.asked.push(src); return answers.shift(); },
    sendInputEvent: (e) => wc.keys.push(e),
    navigationHistory: { goBack: () => wc.asked.push('back') } };
  return wc;
}
const PAGE = { url: 'https://portal.example/form', title: 'Return', text: 'Line 101', parts: [{ ref: 1, kind: 'input', label: 'Line 101', value: '' }] };

test('final: what sends, pays or deletes, in English and French', () => {
  for (const label of ['Submit', 'Pay now', 'Soumettre la déclaration', 'Transmettre', 'Confirmer et payer', 'Delete account', 'Send', 'File the return'])
    assert.ok(pilot.final(label), label);
  for (const label of ['Next', 'Suivant', 'Calculate', 'Line 101', 'Profile', 'Paying customers', '', 'Sign in', 'Sign up',
    'Choose file', 'Upload a file']) assert.ok(!pilot.final(label), label);
  assert.ok(pilot.final('Sign the contract') && pilot.final('Signer'));
});

test('a submit button that only moves the form on is clicked without asking; any other waits', () => {
  const { STEP, touch } = require('../../swim/page.js');
  const button = (label) => ({ type: 'submit', tagName: 'BUTTON', form: {}, disabled: false, innerText: label,
    getAttribute: () => null, scrollIntoView() {}, click() { this.clicked = true; } });
  const on = (el, cmd = { do: 'click', ref: 1 }) => {
    global.document = { querySelector: () => el };
    try { return touch(cmd, require('../../swim/page.js').FINAL.source, STEP.source); } finally { delete global.document; }
  };
  for (const label of ['Next', 'Continue', 'Search', 'Suivant', 'Sign in', 'Save draft']) {
    const el = button(label);
    assert.deepEqual(on(el), { ok: true }, label);
    assert.ok(el.clicked, label);
  }
  for (const label of ['Submit', 'Send', 'Confirm and continue', 'OK', '']) assert.ok(on(button(label)).final, label);
  assert.ok(touch.length === 3);
});

test('a button outside any form only shows something: clicked without asking, unless its label is final', () => {
  const { FINAL, STEP, touch } = require('../../swim/page.js');
  /* A <button> with no type attribute is "submit" to the DOM even with no form (a video page's Show transcript) */
  const button = (label, more = {}) => ({ type: 'submit', tagName: 'BUTTON', form: null, disabled: false, innerText: label,
    getAttribute: () => null, scrollIntoView() {}, click() { this.clicked = true; }, ...more });
  const on = (el) => {
    global.document = { querySelector: () => el };
    try { return touch({ do: 'click', ref: 1 }, FINAL.source, STEP.source); } finally { delete global.document; }
  };
  for (const el of [button('Show transcript'), button('...more'), button('Open panel'), button('Comments', { type: 'image', tagName: 'INPUT' })]) {
    assert.deepEqual(on(el), { ok: true }, el.innerText);
    assert.ok(el.clicked, el.innerText);
  }
  /* a final word still asks, wherever the button is, and the answer says which rule held it */
  const del = button('Delete video');
  assert.deepEqual(on(del), { final: 'Click "Delete video"', why: 'its label says "Delete"' });
  assert.ok(!del.clicked);
  assert.deepEqual(on(button('OK', { form: {} })), { final: 'Click "OK"', why: 'it sends its form' });
});

test('open: only a web address, and the page comes back', async () => {
  const wc = pane([PAGE]);
  assert.match((await pilot.run({ do: 'open', url: 'file:///etc/passwd' }, wc)).error, /http/);
  assert.deepEqual(wc.loaded, []);
  const shown = [];
  assert.deepEqual(await pilot.run({ do: 'open', url: 'https://portal.example/form' }, wc, { show: (u) => shown.push(u) }), PAGE);
  assert.deepEqual([wc.loaded, shown], [['https://portal.example/form'], ['https://portal.example/form']]);
});

test('fill: done in the page, then the page as it stands', async () => {
  const wc = pane([{ ok: true }, PAGE]);
  assert.deepEqual(await pilot.run({ do: 'fill', ref: 1, text: '1000.00' }, wc), PAGE);
  assert.match(wc.asked[0], /"text":"1000.00"/);
});

test('a final click comes back not done, and nothing else is asked of the page', async () => {
  const wc = pane([{ final: 'Click "Submit"', why: 'its label says "Submit"' }]);
  assert.deepEqual(await pilot.run({ do: 'click', ref: 3 }, wc), { final: 'Click "Submit"', why: 'its label says "Submit"', url: 'https://portal.example/form' });
  assert.equal(wc.asked.length, 1);
});

test('Enter waits for the owner; another key is pressed', async () => {
  const wc = pane([PAGE, PAGE]);
  assert.match((await pilot.run({ do: 'press', key: 'Enter' }, wc)).final, /Enter/);
  assert.deepEqual(wc.keys, []);
  await pilot.run({ do: 'press', key: 'tab' }, wc);
  await pilot.run({ do: 'press', key: 'Enter', sure: true }, wc);
  assert.deepEqual(wc.keys.map((k) => `${k.type} ${k.keyCode}`), ['keyDown Tab', 'keyUp Tab', 'keyDown Enter', 'keyUp Enter']);
});

test('Enter in a search field is pressed without asking', async () => {
  const wc = pane([false, PAGE]);
  assert.deepEqual(await pilot.run({ do: 'press', key: 'Enter' }, wc), PAGE);
  assert.match(wc.asked[0], /enterSends|activeElement/);
  assert.deepEqual(wc.keys.map((k) => `${k.type} ${k.keyCode}`), ['keyDown Enter', 'keyUp Enter']);
});

test('nothing is done before a page is open', async () => {
  assert.match((await pilot.run({ do: 'read' }, pane([], ''))).error, /open an address/);
});

test('console: what the page said since it loaded, and each page comes back with its errors', async () => {
  const { EventEmitter } = require('events');
  const annotate = require('../../desktop/annotate');
  const wc = Object.assign(new EventEmitter(), pane([PAGE, PAGE]));
  annotate.watch(wc);
  wc.emit('console-message', { level: 'info', message: 'ready', lineNumber: 1, sourceId: 'https://portal.example/app.js' });
  wc.emit('console-message', { level: 'warning', message: 'slow' });
  wc.emit('console-message', { level: 'error', message: 'TypeError: x is undefined', lineNumber: 9, sourceId: 'https://portal.example/app.js' });
  const all = await pilot.run({ do: 'console' }, wc, { logs: annotate.logs });
  assert.deepEqual(all.logs.map((l) => l.message), ['ready', 'slow', 'TypeError: x is undefined']);
  assert.equal(all.url, 'https://portal.example/form');
  const serious = await pilot.run({ do: 'console', serious: true, most: 1 }, wc, { logs: annotate.logs });
  assert.deepEqual(serious.logs.map((l) => l.message), ['TypeError: x is undefined']);
  const read = await pilot.run({ do: 'read' }, wc, { logs: annotate.logs });
  assert.deepEqual(read.errors.map((l) => [l.message, l.source]), [['TypeError: x is undefined', 'https://portal.example/app.js:9']]);
  wc.emit('did-navigate');
  assert.equal((await pilot.run({ do: 'read' }, wc, { logs: annotate.logs })).errors, undefined);
});

test('shower: a page the pilot opens goes to the window at that thread', () => {
  const main = { n: 'main' }, proj = { n: 'projector' }, home = 'http://127.0.0.1:4747/';
  /* the exposed window holds another place's pane: the main window, in the thread, shows the page */
  assert.equal(pilot.shower('kestrel/t/2', [{ w: proj, url: home + '#/w/swim/t/1', place: 'swim/t/1' }, { w: main, url: home + '#/w/kestrel/t/2', place: '' }, { w: proj, url: home + '#/w/swim/t/1', place: '' }]), main);
  /* the thread's pane is on screen in the exposed window: the page stays there */
  assert.equal(pilot.shower('kestrel/t/1', [{ w: proj, url: home + '#/w/kestrel/t/1', place: 'kestrel/t/1' }, { w: main, url: home + '#/w/kestrel/t/2', place: '' }]), proj);
  /* only the exposed window is at that thread */
  assert.equal(pilot.shower('kestrel/t/1', [{ w: main, url: home + '#/w/swim', place: '' }, { w: proj, url: home + '#/w/kestrel/t/1', place: '' }]), proj);
  /* another thread of the workspace is on screen, not this one: nothing is shown, its own pane is left alone */
  assert.equal(pilot.shower('kestrel/t/1', [{ w: main, url: home + '#/w/kestrel/t/2', place: 'kestrel/t/2' }]), null);
  /* a project's thread read from Zero is the same place */
  assert.equal(pilot.shower('kestrel/t/1', [{ w: main, url: home + '#/w/zero/t/kestrel/1', place: '' }]), main);
  /* the workspace's own pane (no thread: the owner's phone) shows on its pages outside a thread */
  assert.equal(pilot.shower('kestrel', [{ w: main, url: home + '#/w/kestrel/inbox', place: '' }]), main);
});
