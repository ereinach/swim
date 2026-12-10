/* The meeting that floats (desktop/mini.js): which addresses are a meeting. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { meeting } = require('../../desktop/mini');

test('a call floats, not the service around it', () => {
  for (const u of ['https://meet.google.com/gbh-efyh-hba', 'https://meet.google.com/gbh-efyh-hba?authuser=1', 'https://acme.zoom.us/j/123456',
    'https://app.zoom.us/wc/123/join', 'https://teams.microsoft.com/l/meetup-join/19%3a…', 'https://acme.whereby.com/standup', 'https://meet.jit.si/OurRoom'])
    assert.ok(meeting(u), u);
  for (const u of ['https://meet.google.com/', 'https://meet.google.com/landing', 'https://zoom.us/', 'https://teams.microsoft.com/',
    'https://mail.google.com/mail/u/0/', 'https://www.google.com/search?q=meet', '', null])
    assert.ok(!meeting(u), String(u));
});
