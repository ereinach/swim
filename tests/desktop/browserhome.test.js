/* The browser's home (swim/web/browserhome.js): what it lists, servers first, typing filtering, history kept. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const store = {};
const page = { S: { route: { wid: 'w' } }, B: { state: {} }, DESK: null, Date,
  localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; } } };
vm.createContext(page);
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', '..', 'swim', 'web', 'browserhome.js'), 'utf8') + '\nthis.f = { BH, homeRows, visited, history_ };', page);
const { BH, homeRows, visited, history_ } = page.f;

test('the files first, then servers, then the pages visited; typing filters both by address and title', () => {
  visited('https://chat.paloma.example/', 'Sign in');
  visited('http://localhost:5173/', 'Dev');
  visited('https://chat.paloma.example/', 'Sign in');
  visited('about:blank', '');
  assert.equal(history_().length, 2);
  assert.equal(history_().find((h) => h.url.includes('paloma')).n, 1);   /* the same load said twice counts once */
  BH.servers = [{ url: 'http://localhost:5173/', label: 'Start', up: false, launch: 'pnpm dev' }];
  BH.q = '';
  assert.deepEqual(JSON.parse(JSON.stringify(homeRows().map((r) => [r.kind, r.url]))), [['files', ''], ['server', 'http://localhost:5173/'], ['page', 'https://chat.paloma.example/']]);
  BH.q = 'sign';
  assert.deepEqual(JSON.parse(JSON.stringify(homeRows().map((r) => r.url))), ['https://chat.paloma.example/']);
  BH.q = 'star';
  assert.deepEqual(JSON.parse(JSON.stringify(homeRows().map((r) => r.url))), ['http://localhost:5173/']);
  BH.q = 'files';
  assert.deepEqual(JSON.parse(JSON.stringify(homeRows().map((r) => r.kind))), ['files']);
});
