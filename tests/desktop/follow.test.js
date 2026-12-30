'use strict';
/* Whether the thread page follows the conversation's end as it grows (followsEnd, swim/web/thread.js), pure.
   The owner once could not scroll up with a trackpad while an agent worked: a few pixels up stayed "near the end",
   and the next redraw took the page back down. */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '../../swim/web/thread.js'), 'utf8');
const fn = src.match(/function followsEnd\([\s\S]*?\n}\n/)[0];
const followsEnd = new Function(`${fn}; return followsEnd;`)();
const H = 2000, C = 800, END = H - C;

test('a few pixels up, as a trackpad scrolls, is enough to stop following the end', () => {
  assert.strictEqual(followsEnd(true, END, END - 3, C, H), false);
  let on = true, top = END;
  for (let i = 1; i <= 20; i++) { on = followsEnd(on, top, END - 3 * i, C, H); top = END - 3 * i; }
  assert.strictEqual(on, false);
});
test('the page growing below, or a smooth scroll down, keeps following', () => {
  assert.strictEqual(followsEnd(true, END, END, C, H + 300), true);
  assert.strictEqual(followsEnd(true, END, END + 120, C, H + 300), true);
});
test('back down to the end, it follows again; scrolled up, going down without reaching it does not', () => {
  assert.strictEqual(followsEnd(false, END - 200, END, C, H), true);
  assert.strictEqual(followsEnd(false, END - 400, END - 200, C, H), false);
});
