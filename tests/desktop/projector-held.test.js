/* While an agent drives a workspace's browser (swim/pilot.py `held`), the projector never navigates the pane by itself
   (swim/web/projector.js, `auto`): a multi-page form must not change under the agent. The owner's own hands still do. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const store = {};
const el = () => ({ hidden: true, innerHTML: '', value: '', dataset: {}, classList: { toggle() {}, add() {}, remove() {}, contains: () => false },
  style: { setProperty() {} }, getBoundingClientRect: () => ({ left: 0, top: 0, width: 400, height: 300 }), scrollIntoView() {},
  querySelectorAll: () => [], focus() {}, blur() {}, select() {} });
const els = {};
const shown = [];   /* each time the page asks the desktop app for the pane: the address it would load there, or '' */
const desk = { browser: { show: (rect, url, wid) => shown.push(url || ''), hide() {}, go: (url) => shown.push('go:' + url), bounds() {} } };
const workspace = { id: 'w1', browser: null };
const page = {
  window: { swimDesktop: desk }, S: { route: { wid: 'w1', page: 'thread', arg: 'A' } }, esc: (x) => String(x), base: () => '', md: (x) => x,
  devFar: (x) => x,
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  document: { documentElement: { classList: { add() {} }, style: { setProperty() {}, removeProperty() {} } },
    body: { classList: { add() {}, remove() {} } }, querySelector: () => null, activeElement: null },
  $: (s) => (els[s] ||= el()), place() {}, dock() {}, D: {}, partOn: () => true, ws: () => workspace, api: () => new Promise(() => {}),
  threads: {
    A: { id: 'A', title: 'Registry filing', projections: [] },
    D: { id: 'D', artefacts: ['Pricing'], projections: [{ id: 'p1', title: 'Pricing', url: 'https://example.com/pricing' }] },
    E: { id: 'E', projections: [] },
  },
};
page.shownThread = () => page.threads[page.S.route.arg];
vm.createContext(page);
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', '..', 'swim', 'web', 'projector.js'), 'utf8')
  + '\nthis.f = { B, PS, projArrive, projectNew, openBrowser };', page);
const { B, PS, projArrive, projectNew, openBrowser } = page.f;
const go = (arg) => { page.S.route = { wid: 'w1', page: 'thread', arg }; projArrive(); };
const fresh = () => { shown.length = 0; B.open = false; B.cur = null; B.state = {}; PS.place = null; };

test('free: arriving in a thread with a pinned site loads it in the pane', () => {
  fresh(); workspace.browser = null;
  go('A'); go('D');
  assert.ok(shown.includes('https://example.com/pricing'), JSON.stringify(shown));
});

test('held by an agent: arriving in a thread with a pinned site shows the pane as it stands', () => {
  fresh(); workspace.browser = { tid: 'A', title: 'Registry filing' };
  store['browser:w1'] = 'https://old.example/login';   /* where the pane was last seen: not restored either */
  go('A'); go('D');
  assert.equal(B.open, true);
  assert.ok(!shown.some((u) => u && !u.startsWith('go:')), JSON.stringify(shown));
  delete store['browser:w1'];
});

test('held by an agent: a site another thread\'s reply projects is not loaded over its page', () => {
  fresh(); workspace.browser = { tid: 'A', title: 'Registry filing' };
  go('E');
  const t = page.threads.E;
  projectNew(t);
  t.projections.push({ id: 'p9', title: 'Login', url: 'https://other.example/login' });
  projectNew(t);
  assert.ok(!shown.includes('https://other.example/login'), JSON.stringify(shown));
});

test('held by an agent: the owner\'s own click still opens an address', () => {
  fresh(); workspace.browser = { tid: 'A', title: 'Registry filing' };
  go('A');
  openBrowser('https://owner.example');
  assert.ok(shown.includes('https://owner.example'), JSON.stringify(shown));
});
