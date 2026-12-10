/* Swim's windows and the screens they go on.

   Swim may open several windows that talk to each other: `main` (Swim itself, main.js), `projector` (the projector
   on its own, which then holds the browser pane) and `day` (the owner's day). Each has a role; the web app asks its
   own (`win:who`), and the windows pass each other messages through here (`win:send`): open a thread in the main
   window from the day's, project in the projector's window.

   Layouts (layouts.js): for each set of screens this computer has had plugged in, where each window goes. Kept in
   $SWIM_HOME/screens.json. At the start, and when a screen is plugged in or out, the layout of the screens plugged in
   is recognized and the windows put in their places; for screens never kept, Swim does as it always did: one window,
   the projector in it. Settings (web/screens.js) lists them, keeps the windows' places, renames and removes. */
'use strict';
const { BrowserWindow, ipcMain, screen } = require('electron');
const fs = require('fs');
const os = require('os');
const path = require('path');
const L = require('./layouts');

let opts = null;
const others = new Map();   /* role -> its window, for every role but main */
let timer = null;

const FILE = () => path.join(process.env.SWIM_HOME ? process.env.SWIM_HOME.replace(/^~(?=\/|$)/, os.homedir()) : path.join(os.homedir(), '.swim'), 'screens.json');
function read() {
  try { return L.clean(JSON.parse(fs.readFileSync(FILE(), 'utf8'))); } catch { return { layouts: [] }; }
}
function write(data) {
  const file = FILE(), tmp = file + '.tmp';
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(tmp, JSON.stringify(data, null, 2));
  fs.renameSync(tmp, file);
}

const alive = (w) => (w && !w.isDestroyed() ? w : null);
function get(role) { return role === 'main' ? alive(opts.main()) : alive(others.get(role)); }
const roles = () => Object.keys(L.ROLES).filter(get);
function roleOf(wc) { return Object.keys(L.ROLES).find((r) => { const w = get(r); return w && w.webContents === wc; }) || ''; }
/* A Swim page in one of these windows: only it may ask. */
const swim = (e) => !!roleOf(e.sender) && !!e.senderFrame && e.senderFrame.url.startsWith(opts.home + '/');
function told() { for (const r of roles()) get(r).webContents.send('win:roles', roles()); }

/* The page a window shows: the projector's follows the main window, the day's is its own address. */
function address(role) {
  if (role === 'projector') {
    const m = get('main'), url = m ? m.webContents.getURL() : '';
    return opts.home + '/' + (url.includes('#') ? url.slice(url.indexOf('#')) : '');
  }
  return opts.home + '/' + (L.ROLES[role].hash || '');
}

/* A window of that role, opened if it was not. */
function open(role) {
  if (role === 'main') { opts.openMain(); return get('main'); }
  if (!L.ROLES[role]) return null;
  if (get(role)) return get(role);
  const w = new BrowserWindow({
    width: role === 'day' ? 900 : 1100, height: 900, minWidth: 420, minHeight: 360, title: 'Swim · ' + L.ROLES[role].label,
    backgroundColor: '#111111', titleBarStyle: 'hiddenInset', trafficLightPosition: { x: 20, y: 10 },
    webPreferences: { preload: path.join(__dirname, 'preload.js'), sandbox: true, contextIsolation: true, nodeIntegration: false },
  });
  others.set(role, w);
  opts.dress(w, () => address(role));
  /* the pane leaves a window before it closes (main.js) */
  w.on('close', () => opts.leaving(w));
  w.on('closed', () => { if (others.get(role) === w) others.delete(role); opts.changed(role); told(); });
  w.loadURL(address(role)).catch(() => { /* retried by did-fail-load (dress) */ });
  opts.changed(role);
  told();
  return w;
}
function close(role) { const w = role !== 'main' && get(role); if (w) { w.byCode = true; w.close(); } }   /* byCode: not the owner's closing */

/* Put a window at its place: out of full screen first when it must move, then its bounds, then full screen again. */
async function put(w, at) {
  const out = () => new Promise((done) => { w.once('leave-full-screen', done); setTimeout(done, 1500); });
  if (w.isFullScreen()) {
    if (at.full && screen.getDisplayMatching(w.getBounds()).id === at.display) return;
    w.setFullScreen(false);
    await out();
  }
  if (w.isMaximized()) w.unmaximize();
  w.setBounds(at.bounds);
  if (at.full) w.setFullScreen(true);
}

/* The screens plugged in now: their layout, if one is kept, puts the windows. Unknown: one window, as always. */
async function arrange() {
  if (!get('main')) return;
  const displays = screen.getAllDisplays(), layout = L.recognize(read().layouts, displays);
  for (const role of Object.keys(L.ROLES)) {
    if (role === 'main' || role === 'projector') continue;   /* the projector is exposed on a click (expose), not opened with the screens */
    if (!layout || !layout.windows[role] || !L.where(layout, layout.windows[role], displays)) close(role);
  }
  if (displays.length < 2) close('projector');   /* its screen is gone: what it showed goes back to the main window */
  if (!layout) return;
  for (const [role, spot] of Object.entries(layout.windows)) {
    if (role === 'projector') continue;
    const at = L.where(layout, spot, displays), w = at && open(role);
    if (w) await put(w, at).catch(() => {});
  }
}

/* The projector, exposed on another screen: the one it was last on, else the first other than the main window's.
   Answers false when there is no other screen. Moving it, resizing it or closing it is remembered. */
async function expose() {
  const m = get('main');
  if (!m) return false;
  const displays = screen.getAllDisplays(), layout = L.recognize(read().layouts, displays);
  const at = L.exposeAt(layout, displays, screen.getDisplayMatching(m.getBounds()).id);
  if (!at) return false;
  const fresh = !get('projector'), w = open('projector');
  if (fresh) { await put(w, at).catch(() => {}); watch(w); }
  return true;
}
function keep(w) {
  if (!alive(w)) return;
  const displays = screen.getAllDisplays();
  if (displays.length < 2) return;
  const full = w.isFullScreen(), b = full || w.isMaximized() ? w.getNormalBounds() : w.getBounds();
  write({ layouts: L.remember(read().layouts, displays, 'projector', L.spotOf(b, screen.getDisplayMatching(w.getBounds()), full)) });
}
function watch(w) {
  let t = null;
  const later = () => { clearTimeout(t); t = setTimeout(() => keep(w), 600); };
  w.on('move', later); w.on('resize', later);
  w.on('close', () => { clearTimeout(t); keep(w); });
  /* closed by the owner while there are still two screens: they no longer want it exposed */
  w.on('closed', () => { if (!w.byCode && screen.getAllDisplays().length > 1) { const m = get('main'); if (m) m.webContents.send('win:dismissed', 'projector'); } });
}

/* Where each open window is now, to keep. */
function places() {
  const all = {};
  for (const role of roles()) {
    const w = get(role), full = w.isFullScreen();
    const b = full || w.isMaximized() ? w.getNormalBounds() : w.getBounds();
    all[role] = L.spotOf(b, screen.getDisplayMatching(w.getBounds()), full);
  }
  return all;
}

/* What Settings shows: the screens plugged in, the layouts kept, which one is plugged in now, the windows open. */
function list() {
  const displays = screen.getAllDisplays(), kept = read().layouts, now = L.recognize(kept, displays);
  return {
    screens: displays.map(L.screenOf).sort((a, b) => (a.x - b.x) || (a.y - b.y)),
    layouts: kept, current: now ? now.id : '', open: roles(), places: places(),
    roles: Object.fromEntries(Object.entries(L.ROLES).map(([r, v]) => [r, v.label])),
  };
}

/* opts: { home, main(): the main window or null, openMain(), dress(window, address()): the handlers every Swim window
   has, leaving(window): it is about to close, changed(role): a window opened or closed }. */
function start(o) {
  opts = o;
  ipcMain.on('win:who', (e) => { e.returnValue = { role: roleOf(e.sender), roles: roles(), home: L.ROLES[roleOf(e.sender)]?.hash || '' }; });
  /* A message to the window of another role: { from, ...msg }. `focus` brings it forward; the main window, closed, opens. */
  ipcMain.handle('win:send', (e, role, msg) => {
    if (!swim(e) || !L.ROLES[role] || !msg || typeof msg !== 'object') return false;
    let w = get(role);
    if (!w && role !== 'main') return false;
    if (!w) {
      w = open('main');
      w.webContents.once('did-finish-load', () => alive(w) && w.webContents.send('win:message', { ...msg, from: roleOf(e.sender) }));
    } else w.webContents.send('win:message', { ...msg, from: roleOf(e.sender) });
    if (msg.focus) { if (w.isMinimized()) w.restore(); w.show(); w.focus(); }
    return true;
  });
  ipcMain.handle('win:open', (e, role) => { if (swim(e) && role !== 'main' && L.ROLES[role]) { const w = open(role); w.focus(); } return list(); });
  ipcMain.handle('win:close', (e, role) => { if (swim(e)) close(role); return list(); });
  ipcMain.handle('screens:list', (e) => (swim(e) ? list() : null));
  ipcMain.handle('screens:save', (e) => {
    if (!swim(e)) return null;
    write({ layouts: L.save(read().layouts, screen.getAllDisplays(), places()) });
    return list();
  });
  ipcMain.handle('screens:rename', (e, id, name) => {
    if (!swim(e) || typeof name !== 'string' || !name.trim()) return list();
    write({ layouts: read().layouts.map((l) => (l.id === id ? { ...l, name: name.trim().slice(0, 80) } : l)) });
    return list();
  });
  ipcMain.handle('screens:remove', (e, id) => {
    if (!swim(e)) return null;
    write({ layouts: read().layouts.filter((l) => l.id !== id) });
    return list();
  });
  ipcMain.handle('screens:apply', async (e) => { if (swim(e)) await arrange(); return list(); });
  /* A screen plugged in or out: the system settles for a moment, then the windows go to their places. */
  const moved = () => {
    clearTimeout(timer);
    timer = setTimeout(async () => { await arrange().catch(() => {}); for (const r of roles()) get(r).webContents.send('screens:changed'); }, 1500);
  };
  screen.on('display-added', moved);
  screen.on('display-removed', moved);
  ipcMain.handle('win:expose', async (e) => (swim(e) ? expose() : false));
}

module.exports = { start, open, expose, close, get, roles, roleOf, swim, arrange, told };
