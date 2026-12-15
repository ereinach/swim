/* The pilot: an agent acts in its thread's browser pane (swim/pilot.py). The server says what to do, one thing
   at a time (GET /api/browser/next, which waits); this file does it in that thread's pane and hands back the
   page as it then stands (POST /api/browser/done).

   What runs in the page is `look` and `touch` (swim/page.js), sent as text: they get nothing from Swim or Electron.
   Two rules are kept here, whatever was asked: a password field is never typed in, and a click that looks final
   (FINAL, a submit button that is no STEP, or Enter outside a search field) is not done until the server says the owner allowed it (`sure`). */
'use strict';

/* What runs in the page, and what a final step is called: shared with the server's own browser (swim/page.js). */
const { FINAL, STEP, enterSends, look, touch } = require('../swim/page.js');
const { through } = require('./devproxy');
const { placeOf } = require('./panes');
const final = (label) => FINAL.test(String(label || ''));

const KEYS = { enter: 'Enter', tab: 'Tab', escape: 'Escape', esc: 'Escape', space: 'Space', backspace: 'Backspace',
  up: 'Up', down: 'Down', left: 'Left', right: 'Right', pageup: 'PageUp', pagedown: 'PageDown', home: 'Home', end: 'End' };
const pause = (ms) => new Promise((ok) => setTimeout(ok, ms));

/* Wait for the page to come to rest: what a click set off has loaded. */
async function settle(wc, most = 15000) {
  const end = Date.now() + most;
  await pause(350);
  while (wc.isLoading() && Date.now() < end) await pause(150);
  await pause(250);
}

/* The window that shows a page the pilot opens in the pane of `place` (panes.js: a thread, or a workspace outside its
   threads), or null when that place is on no screen. `spots` are the windows in the order they are preferred, each
   { w, url, place }: `place` is set for the one that holds a pane now, and it shows the page only when that pane is the
   place's. The others are asked by their address: the main window opens its projector, or passes the page on to the
   exposed window when its place is exposed. */
function shower(place, spots) {
  const at = spots.find((s) => (s.place ? s.place === place : placeOf(s.url) === place));
  return at ? at.w : null;
}

/* Do one command on a pane's page. `show(url)` puts the address on screen when its workspace is the one shown. */
async function run(cmd, wc, opts = {}) {
  /* every page comes back with the errors its console said since it loaded, when there are some */
  const errors = () => (opts.logs ? opts.logs(wc, { serious: true, most: 5 }).filter((l) => l.level === 'error') : []);
  const page = async () => { const p = await wc.executeJavaScript(`(${look})()`); const e = errors(); return e.length ? { ...p, errors: e } : { ...p }; };
  if (cmd.do === 'open') {
    const url = through(String(cmd.url || ''), opts.home || '');   /* a project's dev server runs where Swim does */
    if (!/^https?:\/\//i.test(url)) return { error: 'An address starts with http:// or https://' };
    if (opts.show) opts.show(url);   /* on screen too, when its workspace is: the page then loads it again, which ends this load */
    await wc.loadURL(url).catch((err) => { if (err.code !== 'ERR_ABORTED') throw err; });
    await settle(wc);
    return page();
  }
  if (!/^https?:\/\//i.test(wc.getURL())) return { error: 'No page is open: open an address first.' };
  if (cmd.do === 'read') return page();
  if (cmd.do === 'console') {   /* what the page said in its console since it loaded: all of it, or its warnings and errors */
    const most = Math.max(1, Math.min(200, Number(cmd.most) || 50));
    return { url: wc.getURL(), logs: opts.logs ? opts.logs(wc, { serious: !!cmd.serious, most }) : [] };
  }
  if (cmd.do === 'back') { wc.navigationHistory.goBack(); await settle(wc); return page(); }
  if (cmd.do === 'shot') {
    const png = (await wc.capturePage()).toPNG();
    if (!png.length || !opts.save) return { error: 'No picture: the browser is not on screen. Open the projector\'s browser, or go by the text.' };
    return { path: opts.save(png), url: wc.getURL() };
  }
  if (cmd.do === 'view' || cmd.do === 'tap' || cmd.do === 'scroll' || cmd.do === 'type') {   /* the phone's view and hands */
    const at = await wc.executeJavaScript('({ w: innerWidth, h: innerHeight })');
    if (cmd.do === 'view') {
      const img = await wc.capturePage();
      if (img.isEmpty()) return { error: 'No picture: the browser is not on screen.' };
      return { image: img.toJPEG(60).toString('base64'), width: at.w, height: at.h, url: wc.getURL(), title: wc.getTitle() };
    }
    if (cmd.do === 'tap') {
      const x = Math.round(Number(cmd.x) * at.w), y = Math.round(Number(cmd.y) * at.h);
      for (const type of ['mouseDown', 'mouseUp']) wc.sendInputEvent({ type, x, y, button: 'left', clickCount: 1 });
      await settle(wc);
      return { url: wc.getURL() };
    }
    if (cmd.do === 'scroll') {
      wc.sendInputEvent({ type: 'mouseWheel', x: Math.round(at.w / 2), y: Math.round(at.h / 2), deltaX: 0, deltaY: -Math.max(-3000, Math.min(3000, Number(cmd.dy) || 0)) });
      await pause(150);
      return { url: wc.getURL() };
    }
    if (await wc.executeJavaScript(`!!(document.activeElement && document.activeElement.type === 'password')`)) return { error: 'A password is typed by the owner on their computer, never here.' };
    await wc.insertText(String(cmd.text || ''));
    return { url: wc.getURL() };
  }
  if (cmd.do === 'press') {
    const key = KEYS[String(cmd.key || '').toLowerCase()];
    if (!key) return { error: `key: one of ${Object.values(KEYS).filter((k, i, a) => a.indexOf(k) === i).join(', ')}` };
    if (key === 'Enter' && !cmd.sure && await wc.executeJavaScript(`(${enterSends})()`)) return { final: 'Press Enter, which may send the form', url: wc.getURL() };
    wc.sendInputEvent({ type: 'keyDown', keyCode: key });
    wc.sendInputEvent({ type: 'keyUp', keyCode: key });
    await settle(wc);
    return page();
  }
  const got = await wc.executeJavaScript(`(${touch})(${JSON.stringify(cmd)}, ${JSON.stringify(FINAL.source)}, ${JSON.stringify(STEP.source)})`);
  if (got.final) return { final: got.final, url: wc.getURL() };
  if (got.error) return got;
  await settle(wc);
  return page();
}

/* Ask the server what to do, for as long as Swim runs. */
function start({ home, token, pane, show, save, logs, useProfile }) {
  const auth = token ? { Authorization: 'Bearer ' + token } : {};   /* a Swim on another machine lets in its owner token */
  const call = async (route, body) => {
    const r = await fetch(home + route, body === undefined ? { headers: auth } : {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Swim': '1', ...auth }, body: JSON.stringify(body) });
    if (!r.ok) throw new Error(`${route}: ${r.status}`);
    return r.json();
  };
  (async () => {
    for (;;) {
      try {
        const cmd = await call('/api/browser/next?per=thread');   /* per=thread: this window has a pane per thread, so threads need not take turns */
        if (!cmd || !cmd.id) continue;
        let result;
        try {
          /* `profile` on a command: the workspace's browser shows that profile first (profiles.js), for the owner too */
          const chose = cmd.profile !== undefined && useProfile ? await useProfile(cmd.wid, cmd.profile) : null;
          if (chose && chose.error) result = chose;
          else {
            const { place, v, ready } = pane(cmd.wid, typeof cmd.tid === 'string' ? cmd.tid : '');
            await ready;   /* a page frozen while out of view carries on first (rest.js) */
            if (v.restoring) await settle(v.webContents);   /* unloaded: loading again as it was */
            result = await run(cmd, v.webContents, { home, show: (url) => show(place, url), save, logs });
            if (result && !result.error && !result.image) result = { ...result, profile: v.pid || 'swim' };
          }
        }
        catch (err) { result = { error: String((err && err.message) || err).slice(0, 300) }; }
        await call('/api/browser/done', { id: cmd.id, result });
      } catch { await pause(5000); }   /* the server is away, or an older one that has no pilot */
    }
  })();
}

module.exports = { start, run, final, look, touch, shower };
