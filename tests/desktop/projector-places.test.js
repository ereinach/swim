/* Each place its own projector (swim/web/projector.js): a thread open on its tab, another closed, each workspace its width. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const store = {}, style = {};
const el = () => ({ hidden: true, innerHTML: '', dataset: {}, classList: { toggle() {}, add() {}, remove() {}, contains: () => false }, style: { setProperty() {} }, getBoundingClientRect: () => ({}), scrollIntoView() {}, querySelectorAll: () => [] });
const els = {};
const page = {
  window: {}, S: { route: { wid: 'w1', page: 'thread', arg: 'A' } }, esc: (x) => String(x), base: () => '', md: (x) => x,
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  document: { documentElement: { classList: { add() {} }, style: { setProperty: (k, v) => { style[k] = v; }, removeProperty: (k) => { delete style[k]; } } },
    body: { classList: { add() {}, remove() {} } }, querySelector: () => null },
  $: (s) => (els[s] ||= el()), place() {}, dock() {}, D: {}, partOn: () => true, ws: () => ({}), api: () => new Promise(() => {}),   /* core.js: every part on */
  threads: { A: { id: 'A', projections: [{ id: 'p1', title: 'Mockup', name: 'm.png' }] }, B: { id: 'B', projections: [] },
    D: { id: 'D', artefacts: ['app.py', 'Pricing'], projections: [{ id: 'p1', title: 'app.py', file: '/w/app.py' }, { id: 'p2', title: 'Pricing', url: 'https://example.com/pricing' }] },
    C: { id: 'C', artefacts: ['Spec'], projections: [{ id: 'p1', title: 'Spec', name: 'old.md' }, { id: 'p2', title: 'Notes', name: 'n.txt' }, { id: 'p3', title: 'Spec', name: 'spec.md' }] } },
};
page.shownThread = () => page.threads[page.S.route.arg];
vm.createContext(page);
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', '..', 'swim', 'web', 'projector.js'), 'utf8')
  + '\nthis.f = { B, projArrive, openProjection, closeProjector, projections, closeTab, isArtefact, kindOf };', page);
const { B, projArrive, openProjection, closeProjector, projections, closeTab, isArtefact, kindOf } = page.f;
const go = (wid, arg) => { page.S.route = { wid, page: 'thread', arg }; projArrive(); };

test('open in thread A on its tab, closed in thread B, and as it was left on coming back', () => {
  go('w1', 'A');
  assert.equal(B.open, false);   /* never seen: closed */
  openProjection(page.threads.A.projections[0]);
  assert.equal(B.open, true);
  go('w1', 'B');
  assert.equal(B.open, false);
  go('w1', 'A');
  assert.equal(B.open, true);
  assert.equal(B.cur.p.id, 'p1');
  closeProjector();
  go('w1', 'B'); go('w1', 'A');
  assert.equal(B.open, false);
});

test('each workspace its own width', () => {
  store['projw:w1'] = '700'; store['projw:w2'] = '400';
  go('w2', 'B');
  assert.equal(style['--pw'], '400px');
  go('w1', 'A');
  assert.equal(style['--pw'], '700px');
  store['projw:w2'] = '0';
  go('w2', 'B');
  assert.equal(style['--pw'], undefined);   /* reset there: the default width */
});

test('a thread with an artefact keeps its projector open, on the artefact, its tab first', () => {
  go('w1', 'C');
  assert.equal(B.open, true);   /* never seen, yet open: it has an artefact */
  assert.equal(B.cur.p.id, 'p3');   /* the newest under the pinned title */
  assert.equal(projections().map((p) => p.id).join(), 'p3,p2');
  assert.equal(isArtefact(B.cur.p), true);
  closeProjector(); closeTab('p3');
  assert.equal(B.open, true);   /* neither the projector nor the artefact closes */
  assert.equal(projections().map((p) => p.id).join(), 'p3,p2');
  openProjection(page.threads.C.projections[1]);
  go('w1', 'B');
  assert.equal(B.open, false);
  go('w1', 'C');
  assert.equal(B.cur.p.id, 'p2');   /* as it was left: on its other tab */
  page.threads.C.artefacts = [];   /* unpinned: it closes as any other */
  closeProjector();
  assert.equal(B.open, false);
});

test('a file opened from a link and an address are artefacts too', () => {
  go('w1', 'D');
  assert.equal(B.open, true);
  assert.equal(B.cur.p.id, 'p1');
  assert.equal(kindOf(B.cur.p), 'code');   /* read and edited where it is, as a file opened from a link */
  assert.equal(projections().every((p) => isArtefact(p)), true);
  assert.equal(isArtefact({ id: 'f:/w/app.py', title: 'app.py', file: '/w/app.py' }), false);   /* a tab of this browser only */
});
