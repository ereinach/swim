/* The meeting that floats: a meeting open in a workspace's browser pane (Meet, Zoom, Teams…) that leaves the screen
   (another workspace, the projector closed, a modal over it) keeps showing in a small window above everything, in a
   corner of the screen, still live: the same page, moved, never loaded again. When its pane comes back to the projector
   it goes back there. Closing the small window takes the owner back to the meeting in Swim, without leaving it. */
'use strict';

/* A meeting's address: a call itself, not the service's home page. */
const MEETINGS = [
  /^https:\/\/meet\.google\.com\/[a-z]{3}-[a-z]{4}-[a-z]{3}\b/i,
  /^https:\/\/([\w-]+\.)?zoom\.us\/(j|wc|s|my)\//i,
  /^https:\/\/teams\.(microsoft|live)\.com\/(l\/meetup-join|v2|_#\/l\/meetup-join|meet)\b/i,
  /^https:\/\/([\w-]+\.)?whereby\.com\/[^/?#]+/i,
  /^https:\/\/meet\.jit\.si\/[^/?#]+/i,
];
const meeting = (url) => MEETINGS.some((re) => re.test(String(url || '')));

const SIZE = { width: 420, height: 270 }, MARGIN = 16;
let held = null;   /* { view, wid, win } */

/* Float a pane: back(wid) is called when the owner closes the small window. */
function float(view, wid, back) {
  if (held && held.view === view) return;
  stop();
  const { BrowserWindow, screen } = require('electron');   /* here: meeting() is tested without Electron */
  const area = screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea;
  const win = new BrowserWindow({
    ...SIZE, minWidth: 240, minHeight: 160, x: area.x + area.width - SIZE.width - MARGIN, y: area.y + area.height - SIZE.height - MARGIN,
    title: view.webContents.getTitle() || 'Meeting', alwaysOnTop: true, fullscreenable: false, minimizable: false,
    backgroundColor: '#111111', show: false,
  });
  win.setAlwaysOnTop(true, 'floating');
  win.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  const fit = () => { const [w, h] = win.getContentSize(); view.setBounds({ x: 0, y: 0, width: w, height: h }); };
  win.contentView.addChildView(view);
  view.at = win;
  fit();
  win.on('resize', fit);
  const title = () => { if (!win.isDestroyed()) win.setTitle(view.webContents.getTitle() || 'Meeting'); };
  view.webContents.on('page-title-updated', title);
  held = { view, wid, win, title };
  /* closed by the owner: the pane leaves the window alive, and Swim shows it again */
  win.on('close', () => { if (held && held.win === win) { letGo(); back(wid); } });
  win.showInactive();   /* above everything, without taking the keys from what the owner is doing */
}

/* The pane out of the small window, which closes. */
function letGo() {
  const h = held;
  held = null;
  if (!h) return;
  if (h.view.webContents && !h.view.webContents.isDestroyed()) h.view.webContents.off('page-title-updated', h.title);
  if (!h.win.isDestroyed()) { h.win.contentView.removeChildView(h.view); if (h.view.at === h.win) h.view.at = null; }
}

/* The pane comes back to the projector: true when it was floating. */
function sink(view) {
  if (!held || held.view !== view) return false;
  stop();
  return true;
}

function stop() {
  const h = held;
  letGo();
  if (h && !h.win.isDestroyed()) h.win.destroy();   /* destroy: no 'close', so no way back asked */
}

const holds = (view) => !!held && held.view === view;

module.exports = { meeting, float, sink, stop, holds };
