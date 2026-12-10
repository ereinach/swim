'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { through } = require('../../desktop/devproxy');

const HOME = 'https://swim.tail1.ts.net';

test('a local address goes through a Swim on another machine', () => {
  assert.equal(through('http://localhost:5173', HOME), HOME + '/dev/5173/');
  assert.equal(through('http://127.0.0.1:3000/a/b?x=1#top', HOME), HOME + '/dev/3000/a/b?x=1#top');
  assert.equal(through('http://0.0.0.0:8080/', HOME), HOME + '/dev/8080/');
});

test('everything else stays as it is', () => {
  assert.equal(through('http://localhost:5173', 'http://127.0.0.1:4747'), 'http://localhost:5173');   /* Swim is here */
  assert.equal(through('https://example.com/x', HOME), 'https://example.com/x');
  assert.equal(through('http://localhost/', HOME), 'http://localhost/');   /* no port: nothing to name */
  assert.equal(through('http://localhost:80/', HOME), 'http://localhost:80/');
  assert.equal(through('nonsense', HOME), 'nonsense');
});
