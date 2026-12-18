/* What the Swim web app can ask of the desktop window. Nothing else of Electron reaches the page. */
const { contextBridge, ipcRenderer } = require('electron');

const send = (name) => (...args) => ipcRenderer.send('browser:' + name, ...args);
/* This window's role (windows.js): main, projector or day; '' for the quick bar. And the roles open now. */
const who = (() => { try { return ipcRenderer.sendSync('win:who') || {}; } catch { return {}; } })();
let roles = who.roles || [];
const heard = [];
ipcRenderer.on('win:roles', (e, r) => { roles = Array.isArray(r) ? r : []; for (const fn of heard) fn([...roles]); });
contextBridge.exposeInMainWorld('swimDesktop', {
  mac: process.platform === 'darwin',
  awake: () => ipcRenderer.send('awake:check'),   /* the owner changed whether the computer stays awake for a thread */   /* the window has no title bar: the page leaves room for the window buttons */
  stale: () => ipcRenderer.invoke('shell:stale'),   /* whether the window's own code changed since it started: true until it is quit and reopened */
  pickFolder: (from) => ipcRenderer.invoke('folder:pick', from),   /* the system's folder picker: a path, or null */
  shot: (rect) => ipcRenderer.invoke('window:shot', rect),   /* a picture of a part of this window (annotating a projected page): PNG as base64, or '' */
  /* the quick bar's window (quick.js): only its page at /quick is heard */
  quickKeys: (keys) => ipcRenderer.invoke('quick:keys', keys),   /* Settings: hold these keys for the quick bar; { ok, keys } */
  quickHeld: () => ipcRenderer.invoke('quick:held'),             /* the keys held now, '' when none */
  quick: {
    hide: () => ipcRenderer.send('quick:hide'),
    pin: (on) => ipcRenderer.send('quick:pin', !!on),          /* while the owner talks, a click elsewhere leaves the bar */
    size: (h, fill) => ipcRenderer.send('quick:size', h, !!fill),   /* how tall the bar's content is; fill: a conversation is shown */
    resize: (o) => ipcRenderer.send('quick:resize', o),        /* the owner drags its grip: { w, h }, { done }, null: back to fitting */
    go: (hash) => ipcRenderer.send('quick:go', hash),          /* open the main window at a page of Swim (#/w/<wid>/t/<tid>) */
    onOpen: (fn) => ipcRenderer.on('quick:open', () => fn()),
    onHidden: (fn) => ipcRenderer.on('quick:hidden', () => fn()),
  },
  /* Swim's other windows (desktop/windows.js): each has a role, and they pass each other messages. */
  windows: {
    role: who.role || 'main',
    home: who.home || '',                                   /* the address this role's window shows, '' when it follows */
    has: (role) => roles.includes(role),                    /* whether a window of that role is open */
    onRoles: (fn) => { heard.push(fn); },                   /* (roles): a window opened or closed */
    send: (role, msg) => ipcRenderer.invoke('win:send', role, msg),   /* to the window of that role; msg.focus brings it forward */
    onMessage: (fn) => { ipcRenderer.on('win:message', (e, m) => fn(m)); },   /* { from, ...msg } */
    open: (role) => ipcRenderer.invoke('win:open', role),
    expose: () => ipcRenderer.invoke('win:expose'),           /* the projector on another screen, the one it was last on; false when there is none */
    onDismissed: (fn) => { ipcRenderer.on('win:dismissed', () => fn()); },   /* the owner closed the exposed window */
    close: (role) => ipcRenderer.invoke('win:close', role),
  },
  /* The layouts of screens kept on this machine (Settings → Screens): each answers what list() does. */
  screens: {
    list: () => ipcRenderer.invoke('screens:list'),         /* { screens, layouts, current, open, places, roles } */
    save: () => ipcRenderer.invoke('screens:save'),         /* keep where the windows are now, for the screens plugged in */
    rename: (id, name) => ipcRenderer.invoke('screens:rename', id, name),
    remove: (id) => ipcRenderer.invoke('screens:remove', id),
    apply: () => ipcRenderer.invoke('screens:apply'),       /* put the windows at their places again */
    onChange: (fn) => { ipcRenderer.on('screens:changed', () => fn()); },   /* a screen was plugged in or out */
  },
  /* The sign-ins shared with the server's own browser (signins.js): look at them now; true when the server was reached. */
  signins: { sync: () => ipcRenderer.invoke('signins:sync') },
  /* The web sessions (sessions.js): look at the plan now, so a reply confirmed goes out at once. */
  sessions: { look: () => ipcRenderer.invoke('sessions:look') },
  /* The owner's browsers whose cookies Swim can read here, each with its profiles; sync one now (or all), true when done (cookies.js). */
  cookies: { browsers: () => ipcRenderer.invoke('cookies:browsers'), sync: (id) => ipcRenderer.invoke('cookies:sync', id) },
  browser: {
    show: send('show'),        /* (rect, url, wid, tid, tab): put that place's pane (its thread's, and which tab: panes.js) on that rectangle of the page, and go to url if given */
    close: send('close'),      /* (wid, tid, tab): a tab closed, its page with it */
    bounds: send('bounds'),    /* (rect): the rectangle moved or changed size */
    hide: send('hide'),        /* the page stays loaded, out of sight */
    go: send('go'),            /* (text): an address, or words to search for */
    back: send('back'),        /* these three and devtools: (wid, tid, tab) names the pane; without, the one on screen */
    forward: send('forward'),
    reload: send('reload'),
    external: send('external'),
    devtools: send('devtools'),   /* open or close the pane's DevTools (its console), in a window of their own */
    pick: () => ipcRenderer.invoke('browser:pick'),   /* annotate: the owner picks a part of the page; its description, or null */
    unpick: send('unpick'),       /* give up on the pick on its way */   /* open the current page in the owner's own browser */
    outside: (url, via) => ipcRenderer.invoke('browser:outside', url, via),   /* open an address in the owner's own browser, not the pane; via: one choose() answered */
    choose: () => ipcRenderer.invoke('browser:choose'),
    profiles: (wid) => ipcRenderer.invoke('browser:profiles', wid),   /* the menu of the profiles the workspace's browser may show (profiles.js) */   /* the menu of the owner's browsers and profiles: { browser, profile }, {} for the default, or null */
    meetings: () => ipcRenderer.invoke('browser:meetings'),   /* the addresses of the meetings open in a pane now (rings.js) */
    capturing: () => ipcRenderer.invoke('browser:capturing'),   /* the workspaces whose browser holds the microphone or the camera now: { <wid>: { mic, cam } } */
    onCapture: (fn) => ipcRenderer.on('browser:capture', (e, now) => fn(now)),   /* (the same): it changed */
    onState: (fn) => ipcRenderer.on('browser:state', (e, state) => fn(state)),
    onWant: (fn) => ipcRenderer.on('browser:want', (e, url, by) => fn(url, by)),   /* a link was clicked in Swim; by 'pilot': the page an agent opened, to show */
    find: send('find'),           /* (text, { findNext, forward }): find in the page (findInPage); findNext true starts again */
    unfind: send('unfind'),       /* the find bar closed: the matches go */
    onFound: (fn) => ipcRenderer.on('browser:found', (e, r) => fn(r)),   /* { active, matches } */
    onActive: (fn) => ipcRenderer.on('browser:active', () => fn()),   /* the owner typed or moved in the pane: they are here */
    onFindKey: (fn) => ipcRenderer.on('browser:findkey', () => fn()),   /* Cmd+F was pressed in the pane itself */
    onOption: (fn) => ipcRenderer.on('browser:option', (e, state) => fn(state)),   /* Option pressed alone ('down'), let go ('up') or with a key ('combo') in the pane: Annotate while held */
  },
});
