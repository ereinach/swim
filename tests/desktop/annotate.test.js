/* Annotate (desktop/annotate.js, swim/web/annotate.js): the picture's crop, the console kept, a pick given up on, and
   the note the agent reads. The script that runs in the page needs a browser: not run here. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { EventEmitter } = require('events');
const annotate = require('../../desktop/annotate');

test('crop: room around the part, at least 480×280, never past the viewport', () => {
  const vp = { width: 1280, height: 720 };
  assert.deepEqual(annotate.crop({ x: 600, y: 300, width: 100, height: 40 }, vp), { x: 410, y: 180, width: 480, height: 280 });
  assert.deepEqual(annotate.crop({ x: 0, y: 0, width: 20, height: 20 }, vp), { x: 0, y: 0, width: 480, height: 280 });
  assert.deepEqual(annotate.crop({ x: 1270, y: 700, width: 50, height: 50 }, vp), { x: 800, y: 440, width: 480, height: 280 });
  assert.deepEqual(annotate.crop({ x: -50, y: -50, width: 2000, height: 2000 }, vp), { x: 0, y: 0, width: 1280, height: 720 });
  assert.deepEqual(annotate.crop({ x: 10, y: 10, width: 100, height: 100 }, { width: 300, height: 200 }), { x: 0, y: 0, width: 300, height: 200 });
});

test('the console: warnings and errors are kept, in both of Electron\'s ways of saying them, and a new page clears them', () => {
  const wc = new EventEmitter();
  annotate.watch(wc);
  wc.emit('console-message', { level: 'error', message: 'TypeError: x is undefined', lineNumber: 12, sourceId: 'https://a.example/app.js' });
  wc.emit('console-message', { level: 'info', message: 'hello' });
  wc.emit('console-message', {}, 2, 'Deprecated API', 3, 'https://a.example/old.js');
  assert.deepEqual(annotate.logs(wc).map((l) => [l.level, l.message, l.source]),
    [['error', 'TypeError: x is undefined', 'https://a.example/app.js:12'], ['warning', 'Deprecated API', 'https://a.example/old.js:3']]);
  for (let i = 0; i < 40; i++) wc.emit('console-message', { level: 'error', message: 'e' + i });
  assert.equal(annotate.logs(wc).length, 15);
  wc.emit('did-navigate');
  assert.deepEqual(annotate.logs(wc), []);
});

/* A pane whose page answers `found` once asked, or never. */
function pane(found) {
  const wc = new EventEmitter();
  Object.assign(wc, { asked: [], isDestroyed: () => false, getZoomFactor: () => 2,
    executeJavaScript: (src) => { wc.asked.push(src); return src === annotate.PICK ? (found === undefined ? new Promise(() => {}) : Promise.resolve(found)) : Promise.resolve(); },
    capturePage: async (r) => { wc.shotAt = r; return { isEmpty: () => false, toPNG: () => Buffer.from('png') }; } });
  annotate.watch(wc);
  return wc;
}

test('pick: the part, its picture taken at the page\'s zoom, the console, and the outline cleared after', async () => {
  const wc = pane({ selector: '#go', rect: { x: 600, y: 300, width: 100, height: 40 }, viewport: { width: 1280, height: 720 } });
  wc.emit('console-message', { level: 'error', message: 'boom' });
  const got = await annotate.pick(wc);
  assert.equal(got.selector, '#go');
  assert.equal(got.shot, Buffer.from('png').toString('base64'));
  assert.deepEqual(wc.shotAt, { x: 820, y: 360, width: 960, height: 560 });
  assert.deepEqual(got.console.map((c) => c.message), ['boom']);
  assert.match(wc.asked.at(-1), /__swimPick\.clear\(\)/);
});

test('pick: given up on when the pane is put away, or when the page leaves', async () => {
  let wc = pane();
  let on = annotate.pick(wc);
  annotate.stop(wc);
  assert.equal(await on, null);
  wc = pane();
  on = annotate.pick(wc);
  wc.emit('did-start-navigation', { isMainFrame: false });
  wc.emit('did-start-navigation', { isMainFrame: true, isSameDocument: true });
  wc.emit('did-start-navigation', { isMainFrame: true });
  assert.equal(await on, null);
  assert.equal(wc.listenerCount('did-start-navigation'), 0);
});

test('the note: the comment first, how to find the part, then its HTML, styles and console', () => {
  const page = { S: {}, DESK: null, document: { addEventListener() {} } };   /* no `$`: core.js loads after this file */
  vm.createContext(page);
  vm.runInContext(fs.readFileSync(path.join(__dirname, '..', '..', 'swim', 'web', 'annotate.js'), 'utf8') + '\nthis.annotateMd = annotateMd;', page);
  const md = page.annotateMd({
    url: 'https://chat.example/', title: 'Sign in', selector: 'main > button.cta', path: 'main', tag: 'button', attrs: { class: 'cta' },
    text: 'Continue', html: '<button class="cta">Continue</button>', components: [{ framework: 'react', name: 'SignIn', file: 'src/SignIn.tsx:40' }],
    styles: { color: 'rgb(0, 0, 0)', display: 'none' }, rect: { x: 10, y: 20, width: 300, height: 48 }, viewport: { width: 1280, height: 720 }, scroll: { x: 0, y: 0 },
    console: [{ level: 'error', message: 'boom', source: 'app.js:3' }],
  }, 'Make it bigger', 'annotation-1.png');
  assert.match(md, /^# Annotation on Sign in\n\nMake it bigger\n\n- Page: https:\/\/chat\.example\/\n- Element: `main > button\.cta`/);
  assert.match(md, /- Drawn by: SignIn \(src\/SignIn\.tsx:40\)/);
  assert.match(md, /- Picture: annotation-1\.png/);
  assert.match(md, /```html\n<button class="cta">Continue<\/button>\n```/);
  assert.match(md, /- color: rgb\(0, 0, 0\)/);
  assert.doesNotMatch(md, /display: none/);
  assert.match(md, /- error: boom \(app\.js:3\)/);
});

test('the note on an HTML page of the projector: the file it was made from, and that it is projected', () => {
  const page = { S: {}, DESK: null, document: { addEventListener() {} } };
  vm.createContext(page);
  vm.runInContext(fs.readFileSync(path.join(__dirname, '..', '..', 'swim', 'web', 'annotate.js'), 'utf8') + '\nthis.annotateMd = annotateMd;', page);
  const md = page.annotateMd({ url: '/work/deck.html', title: 'Deck', projected: 'Deck', selector: 'h1', tag: 'h1', html: '<h1>Hi</h1>', console: [] }, 'Shorter');
  assert.match(md, /^# Annotation on Deck\n\nShorter\n\n- Page: \/work\/deck\.html\n- Projected in this thread's projector as “Deck”/);
});

test('the picker is one file: the pane sends it whole, and the projector\'s pages get it from the server', () => {
  const picker = require('../../swim/pick.js');
  assert.equal(annotate.PICK, `(${picker.pick})()`);
  assert.equal(annotate.crop, picker.crop);
  assert.doesNotThrow(() => new Function(annotate.PICK));
});


test('Option held: on once held alone a moment, off when let go; Option+E (an accent) never; the tray stays until answered', async () => {
  const cls = { add() {}, remove() {} }, el = { classList: cls, focus() {}, hidden: true, innerHTML: '' };
  let picks = 0, unpicks = 0;
  const page = { S: {}, PROJ_ROLE: 'main', B: { open: true, cur: null }, setTimeout, clearTimeout, Promise,
    DESK: { browser: { pick: () => { picks++; return new Promise(() => {}); }, unpick: () => { unpicks++; } } },
    document: { addEventListener() {}, querySelector: () => null }, $: () => el, projector() {}, alert() {} };
  vm.createContext(page);
  vm.runInContext(fs.readFileSync(path.join(__dirname, '..', '..', 'swim', 'web', 'annotate.js'), 'utf8') + '\nthis.AN = AN; this.annotateOption = annotateOption;', page);
  const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));
  page.annotateOption('down'); await wait(200);
  assert.equal(page.AN.on, true); assert.equal(picks, 1);
  page.annotateOption('up');
  assert.equal(page.AN.on, false); assert.equal(unpicks, 1);
  page.annotateOption('down'); page.annotateOption('combo'); await wait(200);
  assert.equal(page.AN.on, false, 'Option+E types a letter');
  page.annotateOption('up');
  page.annotateOption('down'); await wait(200);
  page.AN.close = () => {};   /* a part picked: its tray is open */
  page.annotateOption('up');
  assert.equal(page.AN.on, true, 'the tray waits for its comment');
  page.AN.close = null;
  page.B.open = false; page.AN.on = false; page.AN.hold = false;
  page.annotateOption('down'); await wait(200);
  assert.equal(page.AN.on, false, 'no projector open: nothing');
  page.annotateOption('up');
});
