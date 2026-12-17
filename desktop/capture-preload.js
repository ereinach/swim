/* In each page of the projector's browser (a session preload: capture.js registers it on every workspace's profile):
   tells the desktop window whether the page holds the microphone or the camera now, so the rail shows it (a red dot).
   Electron has no event for it: the page's getUserMedia is wrapped in its own world (`hook`), and each track it hands out
   is followed until it is stopped or ends. The page gets nothing from Swim: the hook only says "audio, video" by a DOM
   event named with a key of this load, which this isolated world passes on. Sandboxed: no other file can be required. */
'use strict';

/* Runs in the page's own world. Says `<audio><video>` ("10": the microphone only) each time it changes. */
function hook(key, win) {
  const w = win || window;
  const MD = w.MediaDevices, MST = w.MediaStreamTrack;
  if (!MD || !MD.prototype.getUserMedia || !MST) return;
  const live = new Set();
  let said = '00';
  const say = () => {
    let a = 0, v = 0;
    for (const t of [...live]) {
      if (t.readyState !== 'live') { live.delete(t); continue; }
      if (t.kind === 'audio') a = 1; else if (t.kind === 'video') v = 1;
    }
    const now = `${a}${v}`;
    if (now === said) return;
    said = now;
    w.dispatchEvent(new w.CustomEvent(key, { detail: now }));
  };
  const take = (t) => {
    if (!t || live.has(t)) return t;
    live.add(t);
    t.addEventListener('ended', say);
    say();
    return t;
  };
  const gum = MD.prototype.getUserMedia;
  MD.prototype.getUserMedia = function (...args) {
    return gum.apply(this, args).then((s) => {
      for (const t of s.getTracks()) take(t);
      return s;
    });
  };
  const stop = MST.prototype.stop, clone = MST.prototype.clone;
  MST.prototype.stop = function (...args) { const r = stop.apply(this, args); if (live.has(this)) say(); return r; };
  /* a copy of a microphone's track holds the microphone too */
  MST.prototype.clone = function (...args) { const c = clone.apply(this, args); return live.has(this) ? take(c) : c; };
}

if (process.type === 'renderer') {
  const { contextBridge, ipcRenderer, webFrame } = require('electron');
  const key = 'swimcapture' + Math.random().toString(36).slice(2);
  window.addEventListener(key, (e) => ipcRenderer.send('pane:capture', String(e.detail || '')));
  if (contextBridge.executeInMainWorld) contextBridge.executeInMainWorld({ func: hook, args: [key] });
  else webFrame.executeJavaScript(`(${hook})(${JSON.stringify(key)})`).catch(() => {});
} else module.exports = { hook };
