/* Screen layouts (desktop/layouts.js): which layout the screens plugged in are, and where each window goes on them. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const L = require('../../desktop/layouts');

const display = (id, x, y, width, height) => ({ id, bounds: { x, y, width, height }, workArea: { x, y: y + 25, width, height: height - 25 } });
const laptop = display(1, 0, 0, 1512, 982);
const big = display(2, -2560, -200, 2560, 1440);   /* the office screen, left of the laptop */

const office = {
  id: 'a', name: 'Office', screens: [L.screenOf(big), L.screenOf(laptop)],
  windows: { main: { screen: 1, x: 0, y: 25, width: 1512, height: 957, full: true }, day: { screen: 2, x: 100, y: 100, width: 900, height: 1200 } },
};
const alone = { id: 'b', name: 'Laptop', screens: [L.screenOf(laptop)], windows: { main: { screen: 1, x: 50, y: 50, width: 1200, height: 800 } } };

test('the screens plugged in are recognized by their ids', () => {
  assert.equal(L.recognize([alone, office], [laptop, big]).id, 'a');
  assert.equal(L.recognize([alone, office], [laptop]).id, 'b');
  assert.equal(L.recognize([office], [laptop]), null);   /* unknown: Swim does as before, one window */
  assert.equal(L.recognize([alone], [laptop, display(3, 1512, 0, 1920, 1080)]), null);
});

test('screens whose ids changed are still recognized by their sizes, left to right', () => {
  const again = [display(11, 0, 0, 1512, 982), display(12, -2560, 0, 2560, 1440)];
  const l = L.recognize([office], again);
  assert.equal(l.id, 'a');
  const m = L.match(l, again);
  assert.equal(m[2].id, 12);
  assert.equal(m[1].id, 11);
  assert.equal(L.recognize([office], [display(11, 0, 0, 1512, 982), display(12, -1920, 0, 1920, 1080)]), null);
});

test('an id match wins over a size match', () => {
  const twin = { ...alone, id: 'c', screens: [{ ...L.screenOf(laptop), id: 99 }] };
  assert.equal(L.recognize([twin, alone], [laptop]).id, 'b');
});

test('bounds are brought inside a screen', () => {
  const area = { x: 0, y: 25, width: 1512, height: 957 };
  assert.deepEqual(L.fit({ x: 1400, y: 900, width: 800, height: 600 }, area), { x: 712, y: 382, width: 800, height: 600 });
  assert.deepEqual(L.fit({ x: -50, y: 0, width: 3000, height: 2000 }, area), { x: 0, y: 25, width: 1512, height: 957 });
  assert.deepEqual(L.fit({ x: 10, y: 40, width: 100, height: 100 }, area), { x: 10, y: 40, width: 100, height: 100 });
});

test('a window goes back on its own screen, wherever the screens were moved', () => {
  const moved = [laptop, display(2, 1512, 0, 2560, 1440)];   /* the big screen now on the right */
  const w = L.where(office, office.windows.day, moved);
  assert.equal(w.display, 2);
  assert.deepEqual(w.bounds, { x: 1612, y: 100, width: 900, height: 1200 });
  assert.equal(L.where(office, office.windows.main, moved).full, true);
  assert.equal(L.where(office, office.windows.day, [laptop]), null);
});

test('saving keeps places in the layout plugged in, or makes a new one', () => {
  const spot = L.spotOf({ x: -2400, y: -100, width: 800, height: 900 }, big, false);
  assert.deepEqual(spot, { screen: 2, x: 160, y: 100, width: 800, height: 900, full: false });
  const same = L.save([alone, office], [laptop, big], { main: spot });
  assert.equal(same.length, 2);
  assert.deepEqual(same[1].windows, { main: spot });
  assert.equal(office.windows.day.width, 900);   /* the list given is not touched */
  const more = L.save([alone], [laptop, big], { main: spot }, () => 'new');
  assert.equal(more.length, 2);
  assert.equal(more[1].id, 'new');
  assert.equal(more[1].name, '2 screens: 2560x1440, 1512x982');
});

test('the screen a window is most on', () => {
  assert.equal(L.mostOn({ x: -300, y: 0, width: 1000, height: 500 }, [laptop, big]).id, 1);
  assert.equal(L.mostOn({ x: -900, y: 0, width: 1000, height: 500 }, [laptop, big]).id, 2);
});

test('a file written by hand is read as far as it makes sense', () => {
  const data = L.clean({ layouts: [office, { id: 3 }, { id: 'x', screens: [], windows: { ghost: { screen: 1, x: 0, y: 0, width: 1, height: 1 } } }] });
  assert.equal(data.layouts.length, 2);
  assert.deepEqual(Object.keys(data.layouts[1].windows), []);
  assert.deepEqual(L.clean(null), { layouts: [] });
});

test('the exposed projector goes where it was last, else to the first screen that is not the main window\'s', () => {
  assert.equal(L.exposeAt(null, [laptop], 1), null);   /* one screen: never a second window on it */
  const first = L.exposeAt(null, [laptop, big], 1);
  assert.equal(first.display, 2);
  const kept = L.remember([office], [laptop, big], 'projector', { screen: 2, x: 300, y: 300, width: 800, height: 600 }, () => 'n');
  assert.equal(kept.length, 1);
  const at = L.exposeAt(kept[0], [laptop, big], 1);
  assert.deepEqual([at.display, at.bounds.x, at.bounds.y], [2, big.bounds.x + 300, big.bounds.y + 300]);
  assert.equal(L.exposeAt(kept[0], [laptop, big], 2).display, 1);   /* the main window is on that screen now: the other one */
});

test('remembering the projector keeps the layout, makes one when the screens are new, and survives a read', () => {
  const made = L.remember([alone], [laptop, big], 'projector', { screen: 2, x: 0, y: 0, width: 500, height: 400 }, () => 'n');
  assert.equal(made.length, 2);
  assert.equal(made[1].id, 'n');
  assert.equal(L.clean({ layouts: made }).layouts[1].last.projector.width, 500);
  assert.equal(alone.last, undefined);   /* the list given is not touched */
});
