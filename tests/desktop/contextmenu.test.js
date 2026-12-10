/* The right click's menu (desktop/contextmenu.js): the entries a browser gives, by what is under the pointer. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { build } = require('../../desktop/contextmenu');

const calls = [];
const act = new Proxy({}, { get: (t, k) => (k === 'openOut' ? () => [{ label: 'Open in Firefox', click() {} }] : (...a) => calls.push([k, ...a])) });
const labels = (items) => items.map((i) => (i.type === 'separator' ? '—' : i.label));
const pick = (items, label) => items.find((i) => i.label === label);

test('the page itself, in the pane: back, forward, reload, and the rest', () => {
  const items = build({ x: 3, y: 4 }, act, { inPane: true, canBack: true, canForward: false, pageURL: 'https://example.com/' });
  assert.deepEqual(labels(items), ['Back', 'Forward', 'Reload', '—', 'Copy page address', 'Open page in', 'Save page as…', 'Print…', 'Select all', '—', 'Inspect']);
  assert.equal(pick(items, 'Forward').enabled, false);
  pick(items, 'Inspect').click();
  assert.deepEqual(calls.pop(), ['inspect', 3, 4]);
});

test('a link in the pane: open it, elsewhere, copy and save its address', () => {
  const items = build({ linkURL: 'https://a.com/x' }, act, { inPane: true });
  assert.deepEqual(labels(items), ['Open link', 'Open link in', 'Copy link address', 'Save link as…', '—', 'Inspect']);
  pick(items, 'Copy link address').click();
  assert.deepEqual(calls.pop(), ['copyText', 'https://a.com/x']);
});

test('a link in a Swim window: the browsers as before, no page entries', () => {
  const items = build({ linkURL: 'https://a.com/x' }, act, {});
  assert.deepEqual(labels(items), ["Open in Swim's browser", '—', 'Open in Firefox', '—', 'Copy link address']);
});

test('an image that is a link: both sections', () => {
  const items = build({ linkURL: 'https://a.com/', srcURL: 'https://a.com/i.png', mediaType: 'image', x: 1, y: 2 }, act, { inPane: true });
  for (const l of ['Open link', 'Open image', 'Copy image', 'Copy image address', 'Save image as…']) assert.ok(pick(items, l), l);
  pick(items, 'Copy image').click();
  assert.deepEqual(calls.pop(), ['copyImage', 1, 2]);
});

test('a field: spelling, undo, the clipboard', () => {
  const items = build({ isEditable: true, misspelledWord: 'helo', dictionarySuggestions: ['hello', 'help'], editFlags: { canUndo: false, canPaste: true } }, act, { inPane: true });
  assert.deepEqual(labels(items), ['hello', 'help', '—', 'Undo', 'Redo', '—', 'Cut', 'Copy', 'Paste', 'Paste and match style', 'Select all', '—', 'Inspect']);
  assert.equal(pick(items, 'Undo').enabled, false);
  pick(items, 'hello').click();
  assert.deepEqual(calls.pop(), ['spell', 'hello']);
});

test('selected text: copy and search', () => {
  const items = build({ selectionText: '  some words here  ' }, act, { inPane: true });
  assert.deepEqual(labels(items), ['Copy', 'Search the web for “some words here”', '—', 'Inspect']);
});

test('nothing to offer in a Swim window off any text or link', () => {
  assert.deepEqual(build({}, act, {}), []);
});
