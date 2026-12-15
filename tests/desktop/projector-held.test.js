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
const tabs = [];   /* and which tab of it */
const asked = [];   /* and the place it asked the pane of: [workspace, thread] */
const desk = { browser: { show: (rect, url, wid, tid, tab) => { shown.push(url || ''); asked.push([wid, tid]); tabs.push(tab || ''); }, hide() {}, go: (url) => shown.push('go:' + url), bounds() {} } };
const workspace = { id: 'w1', browser: null, browsing: [] };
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
  + '\nthis.f = { B, PS, projArrive, projectNew, openBrowser, browserState, newTab, closeTab, openProjection, browserTabs };', page);
const { B, PS, projArrive, projectNew, openBrowser } = page.f;
const go = (arg) => { page.S.route = { wid: 'w1', page: 'thread', arg }; projArrive(); };
const fresh = () => { shown.length = 0; asked.length = 0; workspace.browsing = []; for (const k of Object.keys(store)) if (k.startsWith('btabs:') || k.startsWith('browser:')) delete store[k]; B.tab = ''; B.seat = null; B.at = ''; B.open = false; B.cur = null; B.state = {}; PS.place = null; };

test('free: arriving in a thread with a pinned site loads it in the pane', () => {
  fresh(); workspace.browser = null;
  go('A'); go('D');
  assert.ok(shown.includes('https://example.com/pricing'), JSON.stringify(shown));
});

test('held by an agent: arriving in a thread with a pinned site shows the pane as it stands', () => {
  fresh(); workspace.browser = { tid: 'A', title: 'Registry filing' };
  store['browser:w1/t/D'] = 'https://old.example/login';   /* where the pane was last seen: not restored either */
  go('A'); go('D');
  assert.equal(B.open, true);
  assert.ok(!shown.some((u) => u && !u.startsWith('go:')), JSON.stringify(shown));
  delete store['browser:w1/t/D'];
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

test('each thread has its own page: the pane asked for is the thread\'s, on the address it was left at', () => {
  fresh(); workspace.browser = null;
  store['browser:w1/t/A'] = 'https://a.example/form';
  store['browser:w1/t/E'] = 'https://e.example/docs';
  go('A'); openBrowser();
  assert.deepEqual(asked.at(-1), ['w1', 'A']);
  assert.equal(shown.at(-1), 'https://a.example/form');
  go('E'); openBrowser();
  assert.deepEqual(asked.at(-1), ['w1', 'E']);
  assert.equal(shown.at(-1), 'https://e.example/docs');
  delete store['browser:w1/t/A']; delete store['browser:w1/t/E'];
});

test('news of a pane left a moment ago is not kept as this thread\'s page', () => {
  fresh(); workspace.browser = null;
  go('A'); openBrowser();
  go('E'); openBrowser();
  page.f.browserState({ place: 'w1/t/A', url: 'https://a.example/late' });
  assert.equal(store['browser:w1/t/E'], undefined);
  assert.equal(store['browser:w1/t/A'], 'https://a.example/late');   /* kept as its own thread's */
  assert.notEqual(B.state.url, 'https://a.example/late');
  delete store['browser:w1/t/A'];
  page.f.browserState({ place: 'w1/t/E', url: 'https://e.example/now' });
  assert.equal(store['browser:w1/t/E'], 'https://e.example/now');
  delete store['browser:w1/t/E'];
});

test('this thread\'s agent at work in its pane: a restored address is not loaded over its page; another thread\'s is free', () => {
  fresh(); workspace.browser = null; workspace.browsing = ['A'];
  store['browser:w1/t/A'] = 'https://a.example/form';
  store['browser:w1/t/E'] = 'https://e.example/docs';
  go('A'); openBrowser(undefined, true);
  assert.ok(!shown.some((u) => u), JSON.stringify(shown));
  go('E'); openBrowser(undefined, true);
  assert.equal(shown.at(-1), 'https://e.example/docs');
  delete store['browser:w1/t/A']; delete store['browser:w1/t/E'];
});

test('tabs: Cmd+T opens a tab with a page of its own; each keeps its address; closing one closes its page', () => {
  fresh(); workspace.browser = null;
  const { newTab, closeTab, browserTabs } = page.f, closed = [];
  desk.browser.close = (wid, tid, tab) => closed.push([wid, tid, tab]);
  go('A'); openBrowser('https://one.example');
  assert.equal(tabs.at(-1), '');
  page.f.browserState({ place: 'w1/t/A', url: 'https://one.example/', title: 'One' });
  newTab();
  const second = B.tab;
  assert.match(second, /^b:/);
  assert.equal(tabs.at(-1), second);
  assert.equal(shown.at(-1), '');   /* a new tab starts empty */
  page.f.browserState({ place: 'w1/t/A#' + second, url: 'https://two.example/', title: 'Two' });
  assert.deepEqual(JSON.parse(JSON.stringify(browserTabs())), [{ id: '', title: 'One' }, { id: second, title: 'Two' }]);
  assert.equal(store['browser:w1/t/A'], 'https://one.example/');
  assert.equal(store['browser:w1/t/A#' + second], 'https://two.example/');
  /* another thread has its own tabs; back here, the tab it showed */
  go('E'); openBrowser();
  assert.equal(B.tab, '');
  go('A');
  assert.equal(B.tab, second);
  els['#projtabs'].querySelectorAll = () => [{ dataset: { proj: '' } }, { dataset: { proj: second } }];
  closeTab(second);
  assert.deepEqual(closed, [['w1', 'A', second]]);
  assert.equal(B.tab, '');
  assert.equal(store['browser:w1/t/A#' + second], undefined);
  assert.equal(browserTabs().length, 1);
});

test('tabs: a site a reply projected opens in a tab of its own, not over the page the owner was on', () => {
  fresh(); workspace.browser = null;
  go('A'); openBrowser('https://mine.example');
  go('D');
  page.f.openProjection(page.threads.D.projections[0]);
  assert.equal(B.tab, 'p:p1');
  assert.equal(tabs.at(-1), 'p:p1');
  assert.equal(shown.at(-1), 'https://example.com/pricing');
});
