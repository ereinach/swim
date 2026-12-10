/* Screen sharing in the projector's browser: a meeting (Meet, Zoom, Teams…) asks to share a screen or a window.
   On a Mac that has it, the system's own picker shows (useSystemPicker, macOS 15 and later) and this handler is not called.
   Elsewhere Swim asks: each screen, then the open windows, as buttons of one dialog. The meeting gets what is picked,
   or nothing (Cancel). No sound: Electron captures the system's sound on Windows only. */
'use strict';

const WINDOWS = 8;   /* the windows offered after the screens: a dialog has room for a few buttons, not a hundred */

/* The buttons of the dialog: the screens first, then the windows, each with what it will share. */
function choices(sources) {
  const screens = sources.filter((s) => s.id.startsWith('screen:'));
  const windows = sources.filter((s) => !s.id.startsWith('screen:') && s.name && !/^swim$/i.test(s.name)).slice(0, WINDOWS);
  return [
    ...screens.map((s, i) => ({ label: screens.length > 1 ? `Screen ${i + 1}` : 'Entire screen', source: s })),
    ...windows.map((s) => ({ label: s.name.length > 40 ? s.name.slice(0, 39) + '…' : s.name, source: s })),
  ];
}

async function pick(req, done) {
  const { desktopCapturer, dialog, BrowserWindow } = require('electron');   /* here: choices() is tested without Electron */
  try {
    const sources = await desktopCapturer.getSources({ types: ['screen', 'window'], thumbnailSize: { width: 0, height: 0 } });
    const list = choices(sources);
    if (!list.length) return done(null);
    const host = (() => { try { return new URL(req.securityOrigin || req.frame?.url || '').host; } catch { return ''; } })();
    const parent = BrowserWindow.getFocusedWindow() || BrowserWindow.getAllWindows()[0];
    const { response } = await dialog.showMessageBox(parent, {
      type: 'question', buttons: [...list.map((c) => c.label), 'Cancel'], cancelId: list.length, defaultId: 0,
      message: `Share your screen${host ? ' with ' + host : ''}?`, detail: 'Pick a screen or a window.',
    });
    done(response < list.length ? { video: list[response].source } : null);
  } catch (err) {
    console.error('Screen sharing:', err);
    done(null);
  }
}

/* Called once per browser profile (main.js, profile()). */
function allow(ses) {
  ses.setDisplayMediaRequestHandler(pick, { useSystemPicker: true });
}

module.exports = { allow, choices };
