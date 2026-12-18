/* A site's alert, confirm and prompt name the site (desktop/dialogs-preload.js), followed with a fake page. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { hook } = require('../../desktop/dialogs-preload');

function page(hostname) {
  const shown = [], told = [];
  const win = {
    location: { hostname },
    CustomEvent: class { constructor(n) { this.type = n; } },
    dispatchEvent: (e) => told.push(e.type),
    alert: (m) => { shown.push(m); },
    confirm: (m) => { shown.push(m); return true; },
    prompt: (m, d) => { shown.push(m); return d; },
  };
  hook('k', win);
  return { win, shown, told };
}

test('an alert names the site, www. dropped', () => {
  const { win, shown } = page('www.example.com');
  win.alert('You have been inactive.');
  assert.equal(shown[0], 'example.com says:\n\nYou have been inactive.');
});

test('confirm and prompt still answer as the page expects', () => {
  const { win, shown } = page('bank.example');
  assert.equal(win.confirm('Leave?'), true);
  assert.equal(win.prompt('Name?', 'Ada'), 'Ada');
  assert.equal(shown[1], 'bank.example says:\n\nName?');
});

test('a page with no host says "This page"', () => {
  const { win, shown } = page('');
  win.alert();
  assert.equal(shown[0], 'This page says:\n\n');
});

test('the page says a dialog is coming, before it shows', () => {
  const { win, told } = page('example.com');
  win.alert('x');
  win.confirm('y');
  assert.deepEqual(told, ['k', 'k']);
});
