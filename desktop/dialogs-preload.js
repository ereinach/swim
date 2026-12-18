/* In each page of the projector's browser (a session preload, registered on every workspace's profile by main.js,
   profile()): a site's alert, confirm or prompt names the site. Electron shows them as a system dialog with Swim's icon,
   so "You have been inactive…" from a bank's page read as Swim talking. The page's own functions are wrapped in its own
   world (`hook`) and the text starts with "<site> says:", as Chrome's own dialog does. Still synchronous, still the
   system's dialog: only the text changes. Just before it shows, the page says so (a DOM event named with a key of this
   load, passed on as `pane:dialog`) and Swim brings that tab on screen (main.js), so the owner sees whose it is.
   Sandboxed: no other file can be required. */
'use strict';

/* Runs in the page's own world, so all it needs is inside it. */
function hook(key, win) {
  const w = win || window;
  const says = () => {
    let h = '';
    try { h = String(w.location.hostname || '').replace(/^www\./i, ''); } catch { /* none */ }
    return `${h || 'This page'} says:`;
  };
  for (const name of ['alert', 'confirm', 'prompt']) {
    const own = w[name];
    if (typeof own !== 'function') continue;
    w[name] = function (message, ...rest) {
      if (key) w.dispatchEvent(new w.CustomEvent(key));   /* first, Swim brings its tab on screen */
      return own.call(w, `${says()}\n\n${message === undefined ? '' : String(message)}`, ...rest);
    };
  }
}

if (process.type === 'renderer') {
  const { contextBridge, ipcRenderer, webFrame } = require('electron');
  const key = 'swimdialog' + Math.random().toString(36).slice(2);
  window.addEventListener(key, () => ipcRenderer.send('pane:dialog'));
  if (contextBridge.executeInMainWorld) contextBridge.executeInMainWorld({ func: hook, args: [key] });
  else webFrame.executeJavaScript(`(${hook})(${JSON.stringify(key)})`).catch(() => {});
} else module.exports = { hook };
