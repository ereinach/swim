'use strict';
/* Mail triaged from the list (swim/web/mailtriage.js): the times a snooze offers, a time as ISO, a Shift-click's range. */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '../../swim/web/mailtriage.js'), 'utf8');
const doc = { addEventListener() {} };
const T = new Function('document', `${src}; return { snoozeTimes, snoozeIso, triRange };`)(doc);

test('later today is three hours on, on the hour, and only while it is still today', () => {
  const at = T.snoozeTimes(new Date(2026, 11, 23, 9, 20));   /* a Wednesday morning */
  assert.deepStrictEqual(at.map((o) => o.label), ['Later today', 'Tomorrow', 'Monday']);
  assert.deepStrictEqual([at[0].at.getHours(), at[0].at.getMinutes()], [13, 0]);
  assert.deepStrictEqual([at[1].at.getDate(), at[1].at.getHours()], [24, 8]);
  assert.deepStrictEqual([at[2].at.getDay(), at[2].at.getDate(), at[2].at.getHours()], [1, 28, 8]);
  assert.deepStrictEqual(T.snoozeTimes(new Date(2026, 11, 23, 22, 0)).map((o) => o.label), ['Tomorrow', 'Monday']);
});
test('on a Sunday, tomorrow is Monday: offered once; on a Monday, Monday is next week', () => {
  assert.deepStrictEqual(T.snoozeTimes(new Date(2026, 11, 27, 22, 0)).map((o) => o.label), ['Tomorrow']);
  const mon = T.snoozeTimes(new Date(2026, 11, 28, 22, 0));
  assert.strictEqual(mon[1].at.getDate(), 4);
});
test('a time goes as ISO with its offset, and parses back to itself', () => {
  const d = new Date(2026, 11, 24, 8, 0);
  const iso = T.snoozeIso(d);
  assert.match(iso, /^2026-12-24T08:00:00[+-]\d\d:\d\d$/);
  assert.strictEqual(new Date(iso).getTime(), d.getTime());
});
test('a Shift-click selects from the anchor to the row, both ways', () => {
  const order = ['a', 'b', 'c', 'd'];
  assert.deepStrictEqual(T.triRange(order, 'b', 'd'), ['b', 'c', 'd']);
  assert.deepStrictEqual(T.triRange(order, 'd', 'a'), ['a', 'b', 'c', 'd']);
  assert.deepStrictEqual(T.triRange(order, 'x', 'c'), ['c']);
});
