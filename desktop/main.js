/* The desktop window of Swim.

   A shell around the web app, which the Python server still serves: this file never builds or
   bundles anything. `swim app` starts it (and the server, if it is not running).

   It adds one thing a browser tab cannot do: a browser pane. The web app draws the pane's frame
   and address bar and tells this file where the page goes; the page itself is a second web view
   placed on that rectangle. Each thread has its own pane (panes.js; a workspace has one more for its
   pages outside a thread), and each workspace its own profile, kept between launches, separate from the
   owner's Chrome and from the other workspaces: a sign-in stays in the workspace it was made in, and
   holds in all its threads. A workspace that ticks synced browser profiles has one more partition per profile,
   shown one at a time (profiles.js). Zero's may be granted to others (sessions.js). Pages in the pane get
   nothing from Swim or from Electron. */
const { app, BrowserWindow, Menu, Tray, WebContentsView, clipboard, dialog, ipcMain, powerSaveBlocker, session, shell } = require('electron');
const fs = require('fs');
const path = require('path');

/* The Swim it shows: this computer's, or one on another machine (SWIM_SERVER, set by `swim app --server`,
   private/docs/HOSTING.md), which lets it in by the owner token. */
const HOME = (process.env.SWIM_SERVER || `http://127.0.0.1:${process.env.SWIM_PORT || '4747'}`).replace(/\/+$/, '');
const TOKEN = process.env.SWIM_TOKEN || '';
const REMOTE = !!process.env.SWIM_SERVER;
const sessions = require('./sessions');
const serverMenu = require('./server');
const browsers = require('./browsers');
const contextmenu = require('./contextmenu');
const pilot = require('./pilot');
const { through } = require('./devproxy');
const signins = require('./signins');
const cookies = require('./cookies');
const annotate = require('./annotate');
const quick = require('./quick');
const share = require('./share');
const mini = require('./mini');
const windows = require('./windows');
const profiles = require('./profiles');
const panes = require('./panes');
const rest = require('./rest');
const capture = require('./capture');
require('./legacy').move(app);   /* the sign-ins kept under the old name, moved once */
if (process.env.SWIM_DESKTOP_DATA) app.setPath('userData', process.env.SWIM_DESKTOP_DATA);
/* One window per profile: a second launch (the launcher in the Dock, `swim app` again) shows the one already open and
   ends, never a second copy reading the same sign-ins. A throwaway profile (SWIM_DESKTOP_DATA) has a lock of its own. */
if (!app.requestSingleInstanceLock()) app.exit(0);
else app.on('second-instance', () => app.whenReady().then(open));

/* The profile a workspace's browser shows now: '' Swim's own, else a synced profile's id (profiles.js). */
function active(wid) {
  const o = cookies.offered(wid);
  return profiles.pick(profiles.choiceOf(wid), o && o.map((p) => p.id));
}
/* A workspace's browser partition: the one it shows now, or the one of a given profile ('' its own). Zero's own keeps
   the one all workspaces shared before, and the sign-ins in it. */
function profile(wid, pid) {
  const name = profiles.partition(wid, pid === undefined ? active(wid) : pid);
  const ses = session.fromPartition(name);
  if (!ses.swim) {   /* some sites refuse to sign in to an app that names itself: the pane presents itself as plain Chrome */
    ses.setUserAgent(CHROME);
    /* Google refuses to sign in to a Chrome it can tell is not Google's ("This browser or app may not be secure"):
       its sign-in pages are told Firefox, which it lets in, and none of Chrome's client hints. */
    ses.webRequest.onBeforeSendHeaders((d, done) => {
      if (!googleSignIn(d.url)) return done({ requestHeaders: d.requestHeaders });
      const h = {};
      for (const [k, v] of Object.entries(d.requestHeaders)) if (!/^sec-ch-ua/i.test(k)) h[k] = v;
      h['User-Agent'] = FIREFOX;
      done({ requestHeaders: h });
    });
    if (TOKEN) {   /* a Swim on another machine: a project's page the pane shows through its dev proxy asks as the owner */
      ses.cookies.set({ url: HOME, name: 'swim_token', value: TOKEN, httpOnly: true, secure: HOME.startsWith('https:'),
        sameSite: 'lax', expirationDate: Date.now() / 1000 + 400 * 86400 }).catch(() => {});
    }
    share.allow(ses);   /* a meeting in the pane may share a screen or a window (share.js) */
    capture.watch(ses);   /* each page says when it holds the microphone or the camera (capture.js) */
    capture.watch(ses, 'dialogs-preload.js');   /* a site's alert names the site: not Swim talking (dialogs-preload.js) */
    ses.swim = name;
  }
  return name;
}
const CHROME = app.userAgentFallback.replace(/\s(swim-desktop|Swim|Electron)\/\S+/gi, '');
const FIREFOX = `Mozilla/5.0 (${process.platform === 'darwin' ? 'Macintosh; Intel Mac OS X 10.15' : process.platform === 'win32' ? 'Windows NT 10.0; Win64; x64' : 'X11; Linux x86_64'}; rv:140.0) Gecko/20100101 Firefox/140.0`;
const googleSignIn = (url) => /^https:\/\/accounts\.google\.com\//i.test(url || '');
/* What the page's scripts read agrees with what its requests said: Firefox on Google's sign-in, Chrome elsewhere. */
app.on('web-contents-created', (e, wc) => {
  wc.on('did-start-navigation', (d) => {
    if (!d.isMainFrame || !wc.session.swim) return;
    const ua = googleSignIn(d.url) ? FIREFOX : CHROME;
    if (wc.getUserAgent() !== ua) wc.setUserAgent(ua);
  });
});

let win = null, view = null, shown = false, tray = null, current = 'zero';   /* current: the place whose pane shows (panes.js) */
const views = new Map();   /* place -> its pane, kept loaded while Swim runs */
const last = new Map();   /* workspace -> the place whose pane was shown or driven last: the one the owner's phone sees */
const web = (url) => /^https?:\/\//i.test(url);
/* The window that holds the projector, and so the pane: its own window when a layout opened one (windows.js), else the main one. */
let asked = null;   /* the window that showed the pane last: the main one and the exposed projector may each show it (one at a time) */
const host = () => (asked && !asked.isDestroyed() ? asked : null) || windows.get('projector') || (win && !win.isDestroyed() ? win : null);
const tell = (name, data) => { const h = host(); if (h) h.webContents.send(name, data); };
/* Where the pilot may show a page (pilot.shower): the window that holds the pane now, then the main one, then the exposed projector. */
const spots = () => [shown && view && view.at, win, windows.get('projector')].filter((w) => w && !w.isDestroyed())
  .map((w) => ({ w, url: w.webContents.getURL(), place: shown && view && view.at === w ? panes.placeOfKey(current) : '' }));   /* whichever of its tabs shows */
/* The pane out of the window it is in (view.at). */
function detach() {
  const left = shown ? view : null;
  if (view && shown && view.at && !view.at.isDestroyed()) { annotate.stop(view.webContents); view.at.contentView.removeChildView(view); view.at = null; }
  shown = false;
  if (left) left.left = Date.now();   /* out of view from now: unloaded after a while (rest.js) */
  if (left) setTimeout(() => afloat(left), 800);   /* not for a blink: the page often hides and shows the pane at once */
}
/* A meeting that left the screen floats in a small window of its own (mini.js); closed, Swim shows it again. */
/* A pane whose page is gone (the window closed, its panes closed with it): Electron then gives it no webContents at all. */
const alive = (v) => !!v && !!v.webContents && !v.webContents.isDestroyed();
/* A pane whose page is gone, out of the lists: the next show makes a new one rather than adding a dead view to a window. */
function forget(v) {
  for (const [place, x] of views) if (x === v) views.delete(place);
  if (capturing(v)) { v.capture = null; captured(); }
  if (mini.holds(v)) mini.stop();
  if (view === v) {
    if (shown && v.at && !v.at.isDestroyed()) { try { v.at.contentView.removeChildView(v); } catch { /* already out */ } }
    view = null; shown = false;
  }
  v.at = null;
}
function afloat(v) {
  if ((v === view && shown) || !alive(v) || ![...views.values()].includes(v) || mini.holds(v) || !mini.meeting(v.webContents.getURL())) return;
  const place = [...views].find(([, x]) => x === v)?.[0];
  if (place) mini.float(v, place, back);
}
/* The same page, whatever its query says (Meet adds ?authuser=…). */
function same(a, b) {
  try { const x = new URL(a), y = new URL(b); return x.origin === y.origin && x.pathname.replace(/\/$/, '') === y.pathname.replace(/\/$/, ''); } catch { return false; }
}
/* Panes at rest (rest.js): a pane out of view a long while is unloaded. Never frozen through the debugger: Chromium's
   freeze (Page.setWebLifecycleState) also marks the page hidden, which its "active" never undoes, so a pane frozen once
   came back on screen as a still picture that took no click nor wheel. */
/* SWIM_REST, for trying it: other delays than rest.js's, as JSON ({"unload": ms, "most": n, "least": ms, "every": ms}). */
const TUNE = (() => { try { return JSON.parse(process.env.SWIM_REST || '{}') || {}; } catch { return {}; } })();
const rested = new Map();   /* place -> what its unloaded pane was: { entries, index, url } (rest.remember) */
const busy = (v) => {
  const wc = v.webContents;
  return mini.holds(v) || mini.meeting(wc.getURL()) || capturing(v) || wc.isCurrentlyAudible() || wc.isDevToolsOpened() || wc.isLoading()
    || Date.now() - (v.driven || 0) < rest.DRIVEN;
};
/* Unloaded: the page is closed and its memory given back. Its history is kept, each page with its scroll and its
   form values as Chromium keeps them, and loaded again when the place next asks for its pane (pane). */
function unload(place, v) {
  if (!alive(v) || (v === view && shown)) return;
  const h = v.webContents.navigationHistory;
  let kept = null;
  try { kept = rest.remember(h.getAllEntries(), h.getActiveIndex()); } catch { /* an Electron without it: the page's own memory of the address loads it again */ }
  if (kept && web(kept.url)) { rested.delete(place); rested.set(place, kept); } else rested.delete(place);
  while (rested.size > 60) rested.delete(rested.keys().next().value);
  forget(v);
  v.webContents.close();
}
/* Every half minute: which panes to unload (rest.plan). */
function settle() {
  const now = Date.now();
  const list = [...views].filter(([, v]) => alive(v)).map(([place, v]) => ({ place, left: v === view && shown ? 0 : v.left || now, busy: busy(v) }));
  for (const place of rest.plan(list, now, TUNE).unload) unload(place, views.get(place));
}
function back(place) {
  const fresh = !win;
  open();
  if (fresh) return;
  win.webContents.executeJavaScript(`browserIn(${JSON.stringify(panes.widOf(place))}, undefined, ${JSON.stringify(panes.tidOf(place))}, ${JSON.stringify(panes.tabOf(place))})`).catch(() => {});
}

/* An address as typed: a full one, a bare host, or words to search for. */
function address(text) {
  text = String(text || '').trim();
  if (!text) return '';
  if (/^[a-z][a-z0-9+.-]*:\/\//i.test(text)) return web(text) ? text : '';
  if (/^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(\/|$)/i.test(text)) return 'http://' + text;
  if (!/\s/.test(text) && /^[^/]+\.[a-z0-9-]{2,}(:\d+)?(\/|$)/i.test(text)) return 'https://' + text;
  return 'https://www.google.com/search?q=' + encodeURIComponent(text);
}

/* The favicon of the page on screen, as a data address; none when the pane went to another site since. */
const originOf = (u) => { try { return new URL(u).origin; } catch { return ''; } };
const iconOf = (v) => (v.icon && v.icon.data && v.icon.site === originOf(v.webContents.getURL()) ? v.icon.data : '');
async function favicon(ses, url) {
  if (url.startsWith('data:')) return url.length < 200000 ? url : '';
  try {
    const r = await ses.fetch(url, { signal: AbortSignal.timeout(8000) });
    const type = (r.headers.get('content-type') || '').split(';')[0].trim();
    if (!r.ok || !/^image\//i.test(type)) return '';
    const b = Buffer.from(await r.arrayBuffer());
    return b.length && b.length < 150000 ? `data:${type};base64,${b.toString('base64')}` : '';
  } catch { return ''; }
}

/* The pane of a place, made when first asked for. Its profile is its workspace's. */
function pane(place = current) {
  const wid = panes.widOf(place), had = views.get(place), want = profile(wid);
  if (alive(had) && had.partition === want) return had;
  /* another profile picked (or the one shown unticked): a pane on its partition takes the place, on the same page */
  const url = alive(had) ? had.webContents.getURL() : '';
  const at = alive(had) && had === view && shown && had.at && !had.at.isDestroyed() ? had.at : null;
  const bounds = at ? had.getBounds() : null;
  if (at) detach();
  /* its page is gone (it closed itself, as a payment page may, or its window took it along): a fresh pane in its place */
  if (had) forget(had);
  if (alive(had)) had.webContents.close();
  const v = new WebContentsView({ webPreferences: { partition: want, sandbox: true, contextIsolation: true, nodeIntegration: false } });
  v.partition = want;
  v.pid = active(wid);
  v.left = Date.now();   /* not on screen yet */
  views.set(place, v);
  v.setBorderRadius(11);
  const wc = v.webContents;
  wc.once('destroyed', () => forget(v));
  /* another page: what the last one held went with it (the new one says again what it holds) */
  wc.on('did-navigate', () => { if (capturing(v)) { v.capture = null; captured(); } });
  const push = (error) => {
    if (!host() || wc.isDestroyed() || v !== view) return;
    const o = cookies.offered(wid) || [], p = o.find((x) => x.id === v.pid);
    tell('browser:state', {
      wid, tid: panes.tidOf(place), tab: panes.tabOf(place), place, profiles: o.length,   /* the profile shown, and how many more it could show (web/browserprofile.js) */
      profile: v.pid ? { id: v.pid, name: p ? p.name : v.pid, account: p ? p.account : '', browser: p ? p.browser : '' } : null,
      url: wc.getURL(), title: wc.getTitle(), loading: wc.isLoading(), icon: iconOf(v),
      back: wc.navigationHistory.canGoBack(), forward: wc.navigationHistory.canGoForward(),
      error: typeof error === 'string' ? error : '',
    });
  };
  for (const ev of ['did-start-loading', 'did-stop-loading', 'did-navigate', 'did-navigate-in-page', 'page-title-updated']) wc.on(ev, () => push());
  wc.on('did-fail-load', (e, code, text, url, main) => { if (main && code !== -3) push(text); });
  /* the site's favicon, for the browser's tab: read through the pane's own session (its profile's cookies), kept as a
     data address, so Swim's page never reaches the site itself */
  wc.on('page-favicon-updated', (e, list) => {
    const want = (list || []).find((u) => /^(https?|data):/i.test(u));
    const site = originOf(wc.getURL());
    if (!want || (v.icon && v.icon.src === want)) return;
    favicon(wc.session, want).then((data) => {
      if (wc.isDestroyed() || originOf(wc.getURL()) !== site) return;
      v.icon = { src: want, site, data };
      push();
    });
  });
  /* A link to a new tab opens here; a real pop-up (a sign-in window) opens as a window on the same profile. */
  wc.setWindowOpenHandler(({ url, disposition }) => {
    if (!web(url)) return { action: 'deny' };
    if (disposition === 'new-window') return { action: 'allow' };
    wc.loadURL(url);
    return { action: 'deny' };
  });
  wc.on('context-menu', (e, params) => menu(params, wc, true));
  /* A link the console opens ("Open in new tab", a click on a source's address): in the pane, as a link to a new tab is
     (the pane is one tab); an address that is no web page (devtools://, a script's file) goes nowhere. */
  wc.on('devtools-open-url', (e, url) => { if (web(url)) wc.loadURL(through(url, HOME)).catch(() => {}); });
  wc.on('found-in-page', (e, r) => tell('browser:found', { active: r.activeMatchOrdinal, matches: r.matches }));
  annotate.watch(wc);   /* the console's warnings and errors, for an annotation */
  signins.watch(wid, wc);   /* a shared site's storage, read as its pages load (signins.js) */
  /* Cmd+T in the browser does what it does in Swim (shortcuts.js): back to the address bar. */
  wc.on('before-input-event', (e, input) => {
    const cmd = process.platform === 'darwin' ? input.meta && !input.control : input.control && !input.meta;
    /* Option held in the pane: Annotate while it is held (web/annotate.js, annotateOption) */
    const alone = input.key === 'Alt' && !input.control && !input.meta && !input.shift;
    if ((alone && !input.isAutoRepeat) || (input.type === 'keyDown' && input.alt && !alone)) {
      const h = host();
      if (h && (input.type === 'keyDown' || input.type === 'keyUp')) h.webContents.send('browser:option', !alone ? 'combo' : input.type === 'keyDown' ? 'down' : 'up');
    }
    /* the DevTools, as in a browser: Cmd+Option+I (Ctrl+Shift+I), or F12 */
    if (input.type === 'keyDown' && (input.key === 'F12' || (cmd && (process.platform === 'darwin' ? input.alt : input.shift) && input.code === 'KeyI'))) {
      e.preventDefault(); annotate.devtools(wc); return;
    }
    if (input.type !== 'keyDown' || !cmd || input.shift || input.alt || (input.code !== 'KeyT' && input.code !== 'KeyF')) return;
    e.preventDefault();
    /* Cmd+F: Swim's find bar searches this page (find.js) */
    const h = host();
    if (h) { h.webContents.focus(); h.webContents.send(input.code === 'KeyF' ? 'browser:findkey' : 'browser:want', ''); }
  });
  /* The owner at work in the pane is not away: its window's page is told, every few seconds at most (soup.js). */
  let told = 0;   /* not `active`: that is the profile shown, asked above */
  wc.on('input-event', (e, input) => {
    if (!/^(keyDown|mouseDown|mouseMove|mouseWheel|touchStart)$/.test(input.type) || Date.now() - told < 5000) return;
    told = Date.now();
    tell('browser:active');
  });
  v.push = push;
  if (at) { at.contentView.addChildView(v); v.at = at; view = v; shown = true; v.left = 0; v.setBounds(bounds); }
  /* a pane unloaded while out of view (rest.js): back as it was, its history, scroll and form values with it */
  const was = rested.get(place);
  rested.delete(place);
  if (web(url)) wc.loadURL(url).catch(() => {});
  else if (was) {
    v.restoring = was.url;   /* until it has loaded: the address this pane is on its way to (show) */
    wc.navigationHistory.restore({ entries: was.entries, index: was.index }).catch(() => {}).finally(() => { v.restoring = ''; });
  }
  return v;
}

/* Show another profile in a workspace's browser: '' (or 'swim') its own, else a synced profile ticked for it. Answers
   the profile now shown, or { error } (pilot.js, the bar's menu). */
async function useProfile(wid, pid) {
  pid = pid === 'swim' ? '' : String(pid || '');
  if (pid) {
    await cookies.refresh();
    const o = cookies.offered(wid) || [];
    if (!o.some((p) => p.id === pid)) {
      return { error: `No profile "${pid}" in this workspace's browser. One of: swim${o.map((p) => ', ' + p.id).join('')}.` };
    }
  }
  profiles.choose(wid, pid);
  /* the pane on screen when it is this workspace's, else the one it showed last; its other panes follow when next shown */
  const v = pane(panes.widOf(current) === wid ? current : last.get(wid) || wid);
  if (v === view && v.push) v.push();
  return { profile: v.pid || 'swim' };
}
/* The bar's chip: a menu of the profiles this workspace may show, the one shown ticked. */
async function profileMenu(e, wid) {
  wid = typeof wid === 'string' && wid ? wid : panes.widOf(current);
  await cookies.refresh();
  const o = cookies.offered(wid) || [], now = active(wid);
  const items = [{ label: 'Swim (the sign-ins made here)', type: 'radio', checked: !now, click: () => useProfile(wid, '') }, { type: 'separator' },
    ...o.map((p) => ({ label: `${p.name}${p.account && p.account !== p.name ? ' · ' + p.account : ''}`, sublabel: p.browser, type: 'radio',
      checked: p.id === now, click: () => useProfile(wid, p.id) }))];
  if (!o.length) items.push({ label: 'No browser profile synced here: Preferences → Access', enabled: false });
  Menu.buildFromTemplate(items).popup({ window: BrowserWindow.fromWebContents(e.sender) });
  return true;
}

/* The menu's lines for each browser on this computer, and a submenu of its profiles when it has several.
   pick(browser, profile) is called with the one chosen; with nothing for the default browser. */
function choices(pick) {
  const items = [{ label: 'Open in default browser', click: () => pick() }, { type: 'separator' }];
  for (const b of browsers.list()) {
    const label = 'Open in ' + b.name;
    if (!b.profiles.length) { items.push({ label, click: () => pick(b) }); continue; }
    items.push({ label, submenu: b.profiles.map((p) => ({
      label: p.account && p.account !== p.name ? `${p.name} (${p.account})` : p.name, click: () => pick(b, p.id) })) });
  }
  return items;
}

/* A right click: what a browser offers there (contextmenu.js). On a link, where to open it: the pane, the default browser,
   each browser and its profiles found on this computer. `wc` is the pane's page when the click is in the pane, which
   already is Swim's browser; else the Swim window's page. */
function menu(params, wc, inPane) {
  const outside = (url) => choices((b, profile) => (b ? browsers.open(b, url, profile) : shell.openExternal(url)));
  const act = {
    open: (url) => (inPane ? wc.loadURL(url).catch(() => {}) : tell('browser:want', url)),
    openOut: outside,
    copyText: (text) => clipboard.writeText(text),
    search: (text) => act.open('https://www.google.com/search?q=' + encodeURIComponent(text)),
    edit: (name) => { if (typeof wc[name] === 'function') wc[name](); },
    spell: (word) => wc.replaceMisspelling(word),
  };
  if (inPane) Object.assign(act, {
    download: (url) => wc.downloadURL(url),   /* Electron asks where to save it */
    copyImage: (x, y) => wc.copyImageAt(x, y),
    back: () => wc.navigationHistory.goBack(),
    forward: () => wc.navigationHistory.goForward(),
    reload: () => wc.reload(),
    print: () => wc.print(),
    savePage: async () => {
      const name = (wc.getTitle() || 'page').replace(/[\\/:*?"<>|]+/g, ' ').trim().slice(0, 80) || 'page';
      const r = await dialog.showSaveDialog(BrowserWindow.getFocusedWindow() || win, { defaultPath: name + '.html' });
      if (!r.canceled && r.filePath) wc.savePage(r.filePath, 'HTMLComplete').catch(() => {});
    },
    inspect: (x, y) => { if (!wc.isDevToolsOpened()) wc.openDevTools({ mode: 'detach', activate: true }); wc.inspectElement(x, y); },
  });
  const items = contextmenu.build(params, act, inPane ? {
    inPane, pageURL: wc.getURL(), canBack: wc.navigationHistory.canGoBack(), canForward: wc.navigationHistory.canGoForward(),
  } : {});
  if (items.length) Menu.buildFromTemplate(items).popup({ window: BrowserWindow.getFocusedWindow() || win || undefined });
}

/* The page gives rectangles in its own pixels. */
function place(rect) {
  if (!view || !rect || !view.at || view.at.isDestroyed()) return;
  const z = view.at.webContents.getZoomFactor();
  view.setBounds({ x: Math.round(rect.x * z), y: Math.round(rect.y * z), width: Math.max(0, Math.round(rect.width * z)), height: Math.max(0, Math.round(rect.height * z)) });
}

function go(text) {
  const url = through(address(text), HOME);
  if (url) pane().webContents.loadURL(url).catch(() => { /* reported by did-fail-load */ });
}

/* Only the Swim page of the window that holds the projector may ask. */
const holder = (e) => !!host() && (e.sender === host().webContents || ['main', 'projector'].some((r) => windows.get(r) && windows.get(r).webContents === e.sender)) && !!e.senderFrame && e.senderFrame.url.startsWith(HOME + '/');
function on(name, fn) {
  ipcMain.on('browser:' + name, (e, ...args) => {
    if (!holder(e)) return;
    const from = BrowserWindow.fromWebContents(e.sender);
    if (name === 'show') asked = from;
    else if ((name === 'hide' || name === 'bounds') && shown && view && view.at && view.at !== from) return;   /* the other window holds the pane */
    fn(...args);
  });
}
/* The pane of the place on screen: going to another thread or workspace puts the other one away, still loaded. */
on('show', (rect, url, wid, tid, tab) => {
  if (typeof wid === 'string' && wid) current = panes.key(wid, typeof tid === 'string' ? tid : '', typeof tab === 'string' ? tab : '');
  last.set(panes.widOf(current), current);
  const next = pane(current), h = host();
  if (shown && (view !== next || view.at !== h)) detach();
  view = next;
  mini.sink(view);   /* a meeting floating: back in the projector */
  if (!shown) { h.contentView.addChildView(view); view.at = h; shown = true; }
  view.left = 0;
  place(rect);
  if (url && !same(through(address(url), HOME), view.restoring || view.webContents.getURL())) go(url);   /* the page it shows already: not loaded again (a meeting would be left) */
  view.push();
});
/* A tab the owner closed: its page is closed with it, and nothing is kept of it. */
on('close', (wid, tid, tab) => {
  if (typeof wid !== 'string' || !wid) return;
  const key = panes.key(wid, typeof tid === 'string' ? tid : '', typeof tab === 'string' ? tab : ''), v = views.get(key);
  rested.delete(key);
  if (last.get(wid) === key) last.delete(wid);
  if (!v) return;
  if (v === view && shown) detach();
  forget(v);
  if (alive(v)) v.webContents.close();
});
on('bounds', (rect) => { if (shown) place(rect); });
on('hide', detach);
on('go', go);
/* What the bar asks is for the pane on screen, or the one it names (wid, tid, tab), never "the one shown last": that one
   may be a meeting that left the screen and floats (mini.js), and a reload would leave the call. */
const aimed = (wid, tid, tab) => {
  const v = panes.aim(views, typeof wid === 'string' && wid ? panes.key(wid, typeof tid === 'string' ? tid : '', typeof tab === 'string' ? tab : '') : '', shown ? view : null);
  return alive(v) ? v.webContents : null;
};
const onPane = (fn) => (...place) => { const wc = aimed(...place); if (wc) fn(wc); };
on('back', onPane((wc) => wc.navigationHistory.goBack()));
on('forward', onPane((wc) => wc.navigationHistory.goForward()));
on('reload', onPane((wc) => wc.reload()));
on('devtools', onPane((wc) => annotate.devtools(wc)));
on('unpick', () => { const wc = aimed(); if (wc) annotate.stop(wc); });
on('find', (text, o) => { const wc = aimed(); if (wc && typeof text === 'string' && text) wc.findInPage(text, { findNext: !!(o && o.findNext), forward: !(o && o.forward === false) }); });
on('unfind', () => { const wc = aimed(); if (wc) wc.stopFindInPage('clearSelection'); });
/* The lock's Sync now (web/lock.js): the shared sign-ins are looked at now. Answers whether the server was reached. */
ipcMain.handle('signins:sync', (e) => (holder(e) ? signins.sync() : false));
/* A reply the owner just confirmed (web/mail.js): the outbox is looked at now, not at the next minute. */
ipcMain.handle('sessions:look', (e) => { if (holder(e)) sessions.look(); return true; });
/* Browser profiles synced (cookies.js): Access lists the owner's browsers and their profiles, and syncs one now. */
ipcMain.handle('cookies:browsers', (e) => (holder(e) ? cookies.available() : []));
ipcMain.handle('cookies:sync', (e, id) => (holder(e) ? cookies.sync(typeof id === 'string' ? id : undefined) : false));
/* The microphone and the camera: each pane's page says when it holds one (capture-preload.js), and Swim's pages are told
   the workspaces with one in use, for the red dot on the rail (web/capture.js). */
const capturing = (v) => !!(v && v.capture && (v.capture.mic || v.capture.cam));
const captures = () => capture.tally([...views].filter(([, v]) => alive(v)).map(([place, v]) => ({ wid: panes.widOf(place), capture: v.capture })));
let toldCapture = '{}';
function captured() {
  const now = captures(), json = JSON.stringify(now);
  if (json === toldCapture) return;
  toldCapture = json;
  for (const w of BrowserWindow.getAllWindows()) {
    if (!w.isDestroyed() && w.webContents.getURL().startsWith(HOME + '/')) w.webContents.send('browser:capture', now);
  }
}
ipcMain.on('pane:capture', (e, said) => {
  const v = [...views.values()].find((x) => alive(x) && x.webContents === e.sender);
  if (!v || (e.senderFrame && e.senderFrame !== e.sender.mainFrame)) return;
  v.capture = capture.read(said);
  captured();
});
/* A site's alert, confirm or prompt is about to show (dialogs-preload.js): its tab comes on screen first, in its workspace
   and thread, so the owner sees which page asks. */
ipcMain.on('pane:dialog', (e) => {
  const at = [...views].find(([, x]) => alive(x) && x.webContents === e.sender);
  if (!at || (at[1] === view && shown && win && win.isVisible())) return;
  back(at[0]);
});
ipcMain.handle('browser:capturing', (e) => (e.senderFrame && e.senderFrame.url.startsWith(HOME + '/') ? captures() : {}));
/* The meetings open in a pane now, floating or not (rings.js: a meeting joined rings no more). Any of Swim's windows may ask:
   only meeting addresses are given (mini.meeting), never another page. */
ipcMain.handle('browser:meetings', (e) => (e.senderFrame && e.senderFrame.url.startsWith(HOME + '/')
  ? [...views.values()].filter(alive).map((v) => v.webContents.getURL()).filter(mini.meeting) : []));
/* The bar's chip (web/browserprofile.js): the menu of the profiles a workspace's browser may show. */
ipcMain.handle('browser:profiles', (e, wid) => (holder(e) ? profileMenu(e, wid) : false));
/* Annotate: the owner picks a part of the page on screen; answers what it is, its picture and the console, or null. */
ipcMain.handle('browser:pick', (e) => {
  if (!holder(e)) return null;
  if (!view || !shown) return null;
  return annotate.pick(view.webContents).catch(() => null);
});
/* A picture of a part of Swim's own window, for an annotation on an HTML page of the projector (web/annotate.js): the page
   runs in a sandboxed frame, so the window takes it. `rect` in the page's pixels. Answers PNG as base64, or ''. */
ipcMain.handle('window:shot', async (e, r) => {
  if (!holder(e) || !r || ![r.x, r.y, r.width, r.height].every(Number.isFinite)) return '';
  try {
    const z = e.sender.getZoomFactor ? e.sender.getZoomFactor() : 1;
    const img = await e.sender.capturePage({ x: Math.round(r.x * z), y: Math.round(r.y * z), width: Math.max(1, Math.round(r.width * z)), height: Math.max(1, Math.round(r.height * z)) });
    return img.isEmpty() ? '' : img.toPNG().toString('base64');
  } catch { return ''; }
});
on('external', () => { if (view && web(view.webContents.getURL())) shell.openExternal(view.webContents.getURL()); });
/* A sign-in to an account (Composio's page): the owner's own browser, where they are already signed in, not the pane.
   Asked with invoke, not send: a page newer than this process gets "no handler" back and falls back (core.js outside). */
ipcMain.handle('browser:outside', (e, url, via) => {
  if (!windows.swim(e)) return false;
  if (!web(url)) return true;
  const b = via && browsers.list().find((x) => x.name === via.browser);
  if (b) browsers.open(b, url, b.profiles.some((p) => p.id === via.profile) ? via.profile : undefined);
  else shell.openExternal(url);
  return true;
});
/* The browsers' menu, at the pointer, before there is an address to open (a sign-in asked of the server after):
   answers { browser, profile }, {} for the default browser, or null when the menu is closed without a choice. */
ipcMain.handle('browser:choose', (e) => new Promise((done) => {
  if (!windows.swim(e)) return done(null);
  const items = choices((b, profile) => done(b ? { browser: b.name, profile } : {}));
  /* the menu closes before its click is handled: wait a moment before answering "nothing chosen" */
  Menu.buildFromTemplate(items).popup({ window: BrowserWindow.fromWebContents(e.sender), callback: () => setTimeout(() => done(null), 200) });
}));

/* Keys as the Mac writes them: Alt+Space is ⌥Space. */
function signs(keys) {
  if (process.platform !== 'darwin') return keys;
  const SIGN = { Command: '⌘', Control: '⌃', Alt: '⌥', Shift: '⇧' };
  return keys.split('+').map((k) => SIGN[k] || k).join('');
}
/* Settings picked other keys for the quick bar: hold them now. Answers { ok, keys }. */
ipcMain.handle('quick:keys', (e, want) => {
  if (!windows.swim(e)) return { ok: false, keys: quick.held() };
  return quick.use(want);
});
ipcMain.handle('quick:held', () => quick.held());

/* The window: opened at the start, and again from the menu bar or the Dock after it was closed. */
function open() {
  if (win) { if (win.isMinimized()) win.restore(); win.show(); win.focus(); return; }
  win = new BrowserWindow({
    width: 1440, height: 900, minWidth: 720, minHeight: 520, title: 'Swim', backgroundColor: '#111111',
    /* macOS: no title bar of its own. The page runs to the top edge, so the bar is the colour of the
       workspace, and the three window buttons sit on it (the web app leaves them room: html.desk). */
    titleBarStyle: 'hiddenInset', trafficLightPosition: { x: 20, y: 10 },
    webPreferences: { preload: path.join(__dirname, 'preload.js'), sandbox: true, contextIsolation: true, nodeIntegration: false },
  });
  dress(win, () => HOME);
  win.on('closed', () => {
    detach();
    mini.stop();
    for (const r of windows.roles()) windows.close(r);   /* the other windows go with it, and come back with it */
    for (const v of views.values()) if (alive(v)) v.webContents.close();
    views.clear();
    win = null; view = null; shown = false;
  });
  win.loadURL(HOME).catch(() => { /* retried by did-fail-load */ });
  /* the windows of the layout of the screens plugged in, at their places (windows.js) */
  win.webContents.once('did-finish-load', () => windows.arrange().catch(() => {}));
}

/* What every Swim window has: links out of Swim open in the pane, as the window only ever shows Swim; the right click's
   menu; and the page loaded again until the server answers (it may still be starting, or restarting). */
function dress(w, address) {
  const out = (url) => { if (web(url)) tell('browser:want', url); };
  w.webContents.setWindowOpenHandler(({ url }) => { out(url); return { action: 'deny' }; });
  w.webContents.on('will-navigate', (e, url) => { if (!url.startsWith(HOME + '/')) { e.preventDefault(); out(url); } });
  w.webContents.on('context-menu', (e, params) => menu(params, w.webContents, false));
  w.webContents.on('did-fail-load', (e, code, text, url, main) => {
    if (!main || code === -3 || !String(url).startsWith(HOME)) return;
    setTimeout(() => { if (!w.isDestroyed()) w.loadURL(address()).catch(() => {}); }, 1000);
  });
}

async function start() {
  profiles.load(app.getPath('userData'));
  profile('zero');
  if (TOKEN) {   /* the page's own requests carry the token as the cookie the server set for a browser */
    await session.defaultSession.cookies.set({ url: HOME, name: 'swim_token', value: TOKEN, httpOnly: true,
      secure: HOME.startsWith('https:'), sameSite: 'lax', expirationDate: Date.now() / 1000 + 400 * 86400 }).catch(() => {});
  }
  if (app.dock) app.dock.setIcon(path.join(__dirname, 'icon.png'));
  /* The icon in the menu bar: the S of the logo, which macOS tints to suit the bar ("Template"). */
  tray = new Tray(path.join(__dirname, 'trayTemplate.png'));
  tray.setToolTip('Swim');
  /* The quick bar: Option+Space (or the keys picked in Settings) from anywhere, or the menu bar when another app holds them. */
  const menu = (keys) => tray.setContextMenu(Menu.buildFromTemplate([{ label: 'Open Swim', click: open },
    { label: keys ? `Ask Zero (${signs(keys)})` : 'Ask Zero', click: quick.show }, { type: 'separator' }, ...serverMenu.items(process.env.SWIM_SERVER || ''), { type: 'separator' }, { label: 'Quit Swim', role: 'quit' }]));
  menu('');
  quick.start({ home: HOME, external: (url) => { if (web(url)) shell.openExternal(url); }, changed: menu,
    go: (hash) => {   /* a thread the bar names: in the main window, opened at it when it was closed */
      const fresh = !win;
      open();
      if (fresh) win.loadURL(HOME + '/' + hash).catch(() => {});
      else win.webContents.executeJavaScript(`go(${JSON.stringify(hash)})`).catch(() => {});
    } });
  windows.start({ home: HOME, main: () => win, openMain: open, dress,
    leaving: (w) => { if (view && view.at === w) detach(); },
    changed: (role) => { if (role === 'projector') detach(); } });   /* the projector moved: the page that holds it now shows the pane again */
  open();
  sessions.start({ home: HOME, profile, token: TOKEN });
  signins.start({ home: HOME, profile, token: TOKEN });   /* the sign-ins shared with the server's own browser, kept in step */
  cookies.start({ home: HOME, profile, token: TOKEN });   /* the owner's browser profiles, lending their cookies to the workspaces ticked */
  /* An agent acts in its thread's pane (pilot.js). An address it opens shows in the projector when that thread is on screen:
     in the window whose page is at that thread, never the one that happened to show a pane last. */
  pilot.start({ home: HOME, token: TOKEN, logs: annotate.logs, useProfile,
    /* an agent's own thread's pane; with no thread (the owner's phone), the one its workspace showed last */
    pane: (wid, tid) => {
      const place = tid ? panes.key(wid, tid) : last.get(wid) || wid, v = pane(place);
      last.set(wid, place);
      if (tid) v.driven = Date.now();   /* an agent at work in it: not unloaded meanwhile (rest.js) */
      return { place, v };
    },
    show: (place, url) => { const w = pilot.shower(place, spots()); if (w) w.webContents.send('browser:want', url, 'pilot'); return !!w; },   /* shown, never loaded again: the pilot loads it */
    save: (png) => { const dir = path.join(app.getPath('temp'), 'swim-shots'); fs.mkdirSync(dir, { recursive: true });
      const file = path.join(dir, `page-${Date.now()}.png`); fs.writeFileSync(file, png); return file; } });
  setInterval(settle, TUNE.every || 30 * 1000);   /* panes out of view: unloaded after a while (rest.js) */
  if (process.env.SWIM_SHOT) proof(process.env.SWIM_SHOT);
}

/* For checking the window without a person: open the pane, save a picture of each part, quit. */
function proof(dir) {
  const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));
  win.webContents.once('did-finish-load', async () => {
    try {
      await wait(2500);
      await win.webContents.executeJavaScript(`openBrowser(${JSON.stringify(process.env.SWIM_SHOT_URL || 'https://example.com')})`);
      await wait(5000);
      fs.writeFileSync(path.join(dir, 'window.png'), (await win.webContents.capturePage()).toPNG());
      fs.writeFileSync(path.join(dir, 'pane.png'), (await view.webContents.capturePage()).toPNG());
      fs.writeFileSync(path.join(dir, 'pane.json'), JSON.stringify({ bounds: view.getBounds(), window: win.getContentBounds(), url: view.webContents.getURL(), title: view.webContents.getTitle(), agent: view.webContents.getUserAgent() }, null, 2));
    } catch (err) { fs.writeFileSync(path.join(dir, 'error.txt'), String(err && err.stack || err)); }
    app.quit();
  });
}

/* Keep the computer awake while a thread waits for its session limit to reset and the owner asked
   for it (the limit block in the thread), so Swim can carry on by itself. Checked every minute, and
   at once when the owner ticks or unticks the box. It stops idle sleep, not a closed lid. */
let blocker = null;
async function awake() {
  let want = false;   /* a Swim on another machine does not need this one awake */
  if (!REMOTE) try { want = !!(await (await fetch(HOME + '/api/awake')).json()).awake; } catch { /* the server is away: let it sleep */ }
  if (want && blocker === null) blocker = powerSaveBlocker.start('prevent-app-suspension');
  if (!want && blocker !== null) { powerSaveBlocker.stop(blocker); blocker = null; }
}
ipcMain.on('awake:check', awake);

/* The system's folder picker, where the owner can also make a new folder. Answers its path, or null. */
ipcMain.handle('folder:pick', async (e, from) => {
  if (!windows.swim(e)) return null;
  const r = await dialog.showOpenDialog(BrowserWindow.fromWebContents(e.sender), { defaultPath: from || app.getPath('home'), buttonLabel: 'Use this folder',
    properties: ['openDirectory', 'createDirectory', 'promptToCreate'] });
  return r.canceled || !r.filePaths.length ? null : r.filePaths[0];
});
setInterval(awake, 60 * 1000);

/* Whether this window runs code older than its files: one of them changed since it started (a thread merged). Only
   quitting and reopening it loads them; Settings says so. The readers are loaded again by sessions.js. */
const born = Date.now();
ipcMain.handle('shell:stale', () => {
  try { return fs.readdirSync(__dirname).some((f) => f.endsWith('.js') && fs.statSync(path.join(__dirname, f)).mtimeMs > born); } catch { return false; }
});

app.whenReady().then(start);
/* On a Mac, closing the window leaves Swim in the menu bar and the Dock, as apps there do. */
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
app.on('activate', open);
