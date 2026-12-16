/* Which Swim the window shows, picked from the tray: this computer's, or one on another machine (private/docs/HOSTING.md).
   The choice is kept in $SWIM_HOME/desktop.json, as `swim app --server` keeps it; the window then quits with
   SWITCH, which `swim app` takes as "start me again" and reads the file; Swim.app relaunches itself instead. */
const fs = require('fs');
const os = require('os');
const path = require('path');
const { BrowserWindow, Menu, app } = require('electron');

const SWITCH = 75;   /* the same number as SWITCH in swim/desktop.py */
const file = () => path.join(process.env.SWIM_HOME || path.join(os.homedir(), '.swim'), 'desktop.json');

function kept() { try { return JSON.parse(fs.readFileSync(file(), 'utf8')) || {}; } catch (e) { return {}; } }

function keep(server, token) {
  const data = server ? { server: server.trim().replace(/\/+$/, ''), ...(token ? { token: token.trim() } : {}) } : {};
  fs.mkdirSync(path.dirname(file()), { recursive: true });
  fs.writeFileSync(file(), JSON.stringify(data, null, 2), { mode: 0o600 });
  fs.chmodSync(file(), 0o600);
}

function switchTo(server, token) {
  keep(server, token);
  if (process.env.SWIM_BUNDLE) { app.relaunch(); app.exit(0); return; }   /* Swim.app starts itself again, and reads the file */
  app.exit(SWITCH);
}

/* A small form; its submit goes to swim-connect://, which is caught here and reaches nothing. */
const FORM = (server) => `<!doctype html><meta charset="utf-8"><style>
body{font:13px -apple-system,system-ui,sans-serif;margin:18px;color:#222}label{display:block;margin:10px 0 3px;font-weight:600}
input{width:100%;box-sizing:border-box;padding:6px;font:inherit}button{margin-top:16px;padding:6px 14px;font:inherit}
p{color:#666;margin:4px 0 0}@media(prefers-color-scheme:dark){body{background:#222;color:#eee}input{background:#333;color:#eee;border:1px solid #555}}</style>
<form action="swim-connect://go"><label>Address</label><input name="server" value="${server}" placeholder="https://machine.tailnet.ts.net" autofocus>
<label>Owner token</label><input name="token" type="password" placeholder="printed by \`swim token\` on that machine"><p>Leave the token empty to keep the one saved.</p>
<button>Connect</button></form>`;

function connect() {
  const w = new BrowserWindow({ width: 420, height: 300, resizable: false, minimizable: false, title: 'Connect to a Swim', autoHideMenuBar: true });
  w.webContents.on('will-navigate', (e, url) => {
    if (!url.startsWith('swim-connect:')) return e.preventDefault();
    e.preventDefault();
    const q = new URL(url).searchParams, server = (q.get('server') || '').trim();
    if (!/^https?:\/\//.test(server)) return;
    switchTo(server, q.get('token') || kept().token);
  });
  w.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  w.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(FORM(kept().server || '')));
}

/* The tray menu's entries: where the window points now, and the ways to change it. */
function items(remote) {
  const far = kept().server;
  return [
    { label: remote ? `Showing ${new URL(remote).host}` : "Showing this computer's Swim", enabled: false },
    ...(far && far !== remote ? [{ label: `Show ${new URL(far).host}`, click: () => switchTo(far, kept().token) }] : []),
    ...(remote ? [{ label: "Show this computer's Swim", click: () => switchTo('') }] : []),
    { label: 'Connect to another Swim…', click: connect },
  ];
}

module.exports = { items, kept, SWITCH };
