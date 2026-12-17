/* The quick bar: a floating window over whatever is on screen, opened from anywhere with Option+Space (Alt+Space off
   the Mac, or the keys the owner picks in Settings → General: `use`), where the owner asks Zero (swim/quick.py, web/quick/). The same keys, Esc, or a click elsewhere put it
   away; while the owner talks (the page pins it) a click elsewhere leaves it. It shows the page at /quick, which
   says how tall its content is (size): the window fits it, up to most of the screen below the bar's top. The owner
   resizes it from the grip at the bottom of the page (resize, the window being see-through has no edge of its own to
   drag): that width stays, and that height is then the most it grows to, kept in quick.json; a double click on the grip
   gives it back (resize with nothing). A thread it names opens in the main window (go). */
const { BrowserWindow, app, globalShortcut, ipcMain, screen } = require('electron');
const fs = require('fs');
const path = require('path');

const KEYS = 'Alt+Space';   /* until Settings says otherwise */
let keys = '';   /* the keys held now, '' when none could be taken */
const WIDTH = 680, LOW = 64, NARROW = 420, MARGIN = 24;
let bar = null, pinned = false, ready = false, wanted = false, before = null, opts = null;
let owned = null;   /* { w, h }: the size the owner dragged the bar to, or null */
const ownedFile = () => path.join(app.getPath('userData'), 'quick.json');
function readOwned() {
  try { const o = JSON.parse(fs.readFileSync(ownedFile(), 'utf8')); if (o && +o.w > 0 && +o.h > 0) return { w: +o.w, h: +o.h }; } catch { /* none yet */ }
  return null;
}
function saveOwned() {
  try { if (owned) fs.writeFileSync(ownedFile(), JSON.stringify(owned)); else fs.rmSync(ownedFile(), { force: true }); } catch { /* kept for this session only */ }
}
/* The room on the bar's screen: from its top to the bottom of the work area, and the work area's width. */
function room() {
  if (!bar) return { w: WIDTH, h: 620 };
  const [x, y] = bar.getPosition();
  const { workArea: a } = screen.getDisplayNearestPoint({ x, y });
  return { w: a.width - 2 * MARGIN, h: Math.max(LOW, a.y + a.height - y - MARGIN) };
}
const width = () => Math.max(NARROW, Math.min(room().w, owned ? owned.w : WIDTH));
const most = () => Math.max(LOW, Math.min(room().h, owned ? owned.h : room().h));

function make() {
  bar = new BrowserWindow({
    width: WIDTH, height: 120, show: false, frame: false, transparent: true, resizable: false, movable: true,
    minimizable: false, maximizable: false, fullscreenable: false, skipTaskbar: true, alwaysOnTop: true, hasShadow: true,
    backgroundColor: '#00000000',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), sandbox: true, contextIsolation: true, nodeIntegration: false },
  });
  bar.setAlwaysOnTop(true, 'floating');
  bar.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  ready = false;
  bar.webContents.once('did-finish-load', () => { ready = true; if (wanted) told(); });
  bar.webContents.setWindowOpenHandler(({ url }) => { opts.external(url); return { action: 'deny' }; });
  bar.webContents.on('will-navigate', (e, url) => { if (!url.startsWith(opts.home + '/quick')) { e.preventDefault(); opts.external(url); } });
  bar.on('blur', () => { if (!pinned) hide(); });
  bar.on('closed', () => { bar = null; ready = false; pinned = false; });
  bar.webContents.on('did-fail-load', (e, code, text, url, main) => {
    if (main && code !== -3) setTimeout(() => { if (bar && !bar.isDestroyed()) bar.loadURL(opts.home + '/quick').catch(() => {}); }, 1000);
  });
  bar.loadURL(opts.home + '/quick').catch(() => { /* retried by did-fail-load */ });
}
function told() { if (bar && !bar.isDestroyed()) bar.webContents.send('quick:open'); }

/* On the screen where the pointer is, a fifth of the way down, as a launcher sits. */
function show() {
  if (!bar) make();
  const { workArea: a } = screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
  const [, h] = bar.getSize(), w = Math.min(owned ? owned.w : WIDTH, a.width - 2 * MARGIN);
  bar.setPosition(Math.round(a.x + (a.width - w) / 2), Math.round(a.y + a.height / 5));
  bar.setSize(Math.max(NARROW, w), Math.min(h, most()));
  before = BrowserWindow.getFocusedWindow();
  if (process.platform === 'darwin') app.focus({ steal: true });   /* from another app: Swim comes forward with its bar */
  bar.show(); bar.focus();
  wanted = true;
  if (ready) told();
}
function hide() {
  if (!bar || !bar.isVisible()) return;
  wanted = false;
  bar.hide();
  if (bar && !bar.isDestroyed()) bar.webContents.send('quick:hidden');
  /* back to the app the owner was in: on a Mac, Swim steps aside unless its own window was the one in front */
  if (process.platform === 'darwin' && !(before && !before.isDestroyed() && before !== bar)) app.hide();
}
function toggle() { if (bar && bar.isVisible() && bar.isFocused()) hide(); else show(); }

/* Only the bar's own page may ask. */
function on(name, fn) {
  ipcMain.on('quick:' + name, (e, ...args) => {
    if (!bar || e.sender !== bar.webContents || !e.senderFrame || !e.senderFrame.url.startsWith(opts.home + '/quick')) return;
    fn(...args);
  });
}

/* opts: { home, go(hash): open the main window at a page of Swim, external(url): an address out of Swim }.
   Takes the keys Settings names (else KEYS) and answers them, or '' when another app holds them. */
async function start(o) {
  opts = o;
  owned = readOwned();
  on('hide', hide);
  on('pin', (yes) => { pinned = !!yes; });
  /* h: how tall the content is; fill: a conversation is shown, so the bar takes the height the owner gave it */
  on('size', (h, fill) => {
    if (!bar || typeof h !== 'number' || !isFinite(h)) return;
    const [w, now] = bar.getSize(), next = fill && owned ? most() : Math.max(LOW, Math.min(most(), Math.round(h)));
    if (next !== now || w !== width()) bar.setSize(width(), next);
  });
  /* the owner drags the grip: { w, h } the size wanted, { done: true } once let go (then kept), null to give it back */
  on('resize', (o) => {
    if (!bar) return;
    if (o === null) { owned = null; saveOwned(); return; }
    if (!o || typeof o !== 'object') return;
    if (o.done) { if (owned) saveOwned(); return; }
    const r = room(), w = Math.round(+o.w), h = Math.round(+o.h);
    if (!isFinite(w) || !isFinite(h)) return;
    owned = { w: Math.max(NARROW, Math.min(r.w, w)), h: Math.max(LOW, Math.min(r.h, h)) };
    bar.setSize(owned.w, owned.h);
  });
  on('go', (hash) => {
    if (typeof hash !== 'string' || !/^#\/[\w/%.~-]*$/.test(hash)) return;
    pinned = false; before = null;
    if (bar) { wanted = false; bar.hide(); bar.webContents.send('quick:hidden'); }
    opts.go(hash);
  });
  app.on('will-quit', () => { if (keys) globalShortcut.unregister(keys); });
  let want = KEYS;
  try { want = (await (await fetch(opts.home + '/api/ws/zero/quick/keys')).json()).keys || KEYS; } catch { /* the server is away */ }
  return use(want).keys;
}

/* Hold these keys instead of the ones held now. When another app holds them (or Electron does not know them), the
   ones before are kept, and the answer says so: { ok, keys: what is held now }. */
function use(want) {
  if (typeof want !== 'string' || !want || want === keys) return { ok: !!want && want === keys, keys };
  const before = keys;
  if (before) globalShortcut.unregister(before);
  let ok = false;
  try { ok = globalShortcut.register(want, toggle); } catch { ok = false; }
  if (ok) keys = want;
  else {
    console.warn(`The quick bar's keys (${want}) are taken by another app: open it from the menu bar.`);
    keys = before && globalShortcut.register(before, toggle) ? before : '';
  }
  if (opts.changed) opts.changed(keys);
  return { ok, keys };
}

module.exports = { start, use, show, hide, toggle, KEYS, held: () => keys };
