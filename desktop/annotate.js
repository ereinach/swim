/* Annotate: the owner points at a part of the page in the browser pane and says something about it, for the thread's agent.

   A small script is put in the page: the part under the pointer is outlined, a click picks it (and does nothing else to the
   page), Escape gives up. What is picked is described as an agent can use it (docs: what to send the AI):
   - a selector, unique in the page, and the path of its parents: what finds it again, in the page and in the code;
   - its tag, attributes, text and a cut of its HTML: what a search in the project's sources finds;
   - the component that drew it and its source file, when the page is a development build that says so (React, Vue, Svelte);
   - a few of its computed styles, its box, the viewport and the scroll: the box alone means nothing once the page scrolls,
     the window is resized or the page changes, so it is context, never the way to find it;
   - a picture of it, outlined, with some of what surrounds it: what it looks like, which the DOM does not say;
   - what the page said in its console lately (warnings and errors).
   The pane also opens its DevTools (the console), and keeps the console's last messages for the next annotation. */
'use strict';

/* What runs in the page (swim/pick.js, shared with the projector's HTML pages). Answers the part picked, or null.
   The outline stays until clear(), for the picture. `crop`: the part of the viewport the picture takes. */
const picker = require('../swim/pick.js');
const { crop } = picker;
const PICK = `(${picker.pick})()`;

/* The console's last messages, per pane, since its page loaded: for an annotation (its warnings and errors) and for an
   agent working in the browser, which reads them all (pilot.js, `console`). */
const LOGS = new WeakMap();
const KEEP = 200;
const SERIOUS = new Set(['warning', 'error']);
function watch(wc) {
  const list = [];
  LOGS.set(wc, list);
  wc.on('console-message', (e, ...old) => {
    /* Electron 35 and later give one event with its details; before, they came as arguments */
    const level = typeof e.level === 'string' ? e.level : ['verbose', 'info', 'warning', 'error'][old[0]] || 'info';
    const message = e.message ?? old[1] ?? '', line = e.lineNumber ?? old[2] ?? 0, source = e.sourceId ?? old[3] ?? '';
    if (/^Electron Security Warning/.test(message)) return;   /* Electron's own, about the pane, not the page */
    list.push({ level, message: String(message).slice(0, 1000), source: source ? `${String(source).slice(0, 160)}:${line}` : '', at: new Date().toISOString() });
    if (list.length > KEEP) list.splice(0, list.length - KEEP);
  });
  /* a new page starts a new console */
  wc.on('did-navigate', () => { list.length = 0; });
}
/* The last `most` messages; `serious`: only the warnings and errors. */
const logs = (wc, { serious = true, most = 15 } = {}) => (LOGS.get(wc) || []).filter((l) => !serious || SERIOUS.has(l.level)).slice(-most);

/* A pick on its way, per pane: stop() gives up on it (the pane put away, a new pick asked). */
const PICKS = new WeakMap();
function stop(wc) {
  const p = PICKS.get(wc);
  if (p) p(null);
  if (wc && !wc.isDestroyed()) wc.executeJavaScript('window.__swimPick && window.__swimPick.stop(null)').catch(() => {});
}

/* Let the owner pick a part of the page: answers its description, its picture (PNG, base64) and the console, or null. */
async function pick(wc) {
  stop(wc);
  const found = await new Promise((done) => {
    let over = false;
    const end = (v) => { if (over) return; over = true; PICKS.delete(wc); wc.off('did-start-navigation', away); done(v); };
    const away = (e) => { if (e && (e.isMainFrame === false || e.isSameDocument)) return; end(null); };   /* the page left (not an app changing its own address): nothing was picked on it */
    PICKS.set(wc, end);
    wc.on('did-start-navigation', away);
    wc.executeJavaScript(PICK, true).then(end, () => end(null));
  });
  if (!found) return null;
  let shot = '';
  try {
    const z = wc.getZoomFactor ? wc.getZoomFactor() : 1, a = crop(found.rect, found.viewport);
    const img = await wc.capturePage({ x: Math.round(a.x * z), y: Math.round(a.y * z), width: Math.round(a.width * z), height: Math.round(a.height * z) });
    shot = img.isEmpty() ? '' : img.toPNG().toString('base64');
  } catch { /* described without a picture */ }
  wc.executeJavaScript('window.__swimPick && window.__swimPick.clear()').catch(() => {});
  return { ...found, console: logs(wc), shot };
}

/* The pane's DevTools, in a window of their own: opened, or closed when they are. */
function devtools(wc) {
  if (wc.isDevToolsOpened()) wc.closeDevTools();
  else wc.openDevTools({ mode: 'detach', activate: true });
}

module.exports = { PICK, crop, watch, logs, pick, stop, devtools };
