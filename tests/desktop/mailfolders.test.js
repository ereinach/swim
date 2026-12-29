/* Sent and Drafts (swim/web/mailfolders.js): the rows drawn from a listing. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');

global.esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
global.when = (d) => `at ${d}`;
const { folderRows } = require(path.join(__dirname, '..', '..', 'swim', 'web', 'mailfolders.js'));

test('a sent row says whom it went to and opens its conversation', () => {
  const html = folderRows('sent', { rows: [{ key: 'k1', to: ['Ada', 'Bob'], subject: 'Contract', snippet: 'See <you>', date: 'd' }] }, '#/w/acme');
  assert.match(html, /data-go="#\/w\/acme\/m\/k1"/);
  assert.match(html, /To: Ada, Bob/);
  assert.match(html, /See &#60;you&#62;/);
});
test('a draft row is marked Draft, opens to edit and has a Discard', () => {
  const html = folderRows('drafts', { rows: [{ key: 'k2', mid: 'd1', to: [], subject: 'Plan', snippet: '', date: 'd', files: true }] });
  assert.match(html, /class="mdraftword">Draft</);
  assert.match(html, /data-fdraft="0"/);
  assert.match(html, /data-fdrop="0"/);
  assert.match(html, /\(no recipient\)/);
  assert.match(html, /Attachment/);
});
test('an empty folder says so', () => {
  assert.match(folderRows('drafts', { rows: [] }), /No drafts/);
  assert.match(folderRows('sent', null), /Nothing sent/);
});
