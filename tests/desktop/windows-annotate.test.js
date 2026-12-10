/* Annotating in the projector's own window (web/windows.js): the note goes to the thread the page belongs to, the main
   window going there first; and the main window, loaded, has the projector's window load again (new code in both). */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const web = (f) => fs.readFileSync(path.join(__dirname, '..', '..', 'swim', 'web', f), 'utf8');
/* placeOfHash, as projector.js has it */
const place = web('projector.js').match(/const placeOfHash = [\s\S]*?\n};\n/)[0];

function windowAs(role, hash) {
  const sent = [], attached = [];
  let heard = null, reloaded = 0;
  const page = {
    S: { shown: hash, route: {} }, PROJ_ROLE: role, setTimeout, Promise,
    location: { reload: () => { reloaded++; } },
    document: { documentElement: { classList: { add() {} } } },
    window: { addEventListener() {} },
    DESK: { windows: { has: (r) => r !== role, send: (to, m) => sent.push([to, m]), onMessage: (fn) => { heard = fn; }, onRoles() {}, onDismissed() {} }, screens: { onChange() {} } },
    projExposed: () => false, annotateAttach: (f, note) => attached.push([page.location.hash, note]),
  };
  let at = hash;
  Object.defineProperty(page.location, 'hash', { get: () => at, set: (h) => { at = h; page.S.shown = h; } });   /* the router draws at once */
  vm.createContext(page);
  vm.runInContext(place + web('windows.js'), page);
  return { page, sent, attached, hear: (m) => heard(m), reloads: () => reloaded };
}

test('a note from the projector\'s window lands in its own thread: the main window goes there first', async () => {
  const main = windowAs('main', '#/w/swim/t/1');
  assert.equal(JSON.stringify(main.sent), JSON.stringify([['projector', { reload: true }]]), 'loaded: the projector\'s window loads again');
  await main.hear({ annotate: [{ selector: 'h1' }, 'Shorter'], hash: '#/w/kestrel/t/2' });
  assert.equal(JSON.stringify(main.attached), JSON.stringify([['#/w/kestrel/t/2', 'Shorter']]));
  await main.hear({ annotate: [{ selector: 'h2' }, 'Again'], hash: '#/w/kestrel/t/2' });
  assert.equal(main.attached.length, 2, 'already there: attached at once');
});

test('the projector\'s window loads again when the main window does', async () => {
  const proj = windowAs('projector', '#/w/kestrel/t/2');
  await proj.hear({ reload: true });
  assert.equal(proj.reloads(), 1);
});
