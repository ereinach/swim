'use strict';

/* ----------------------------------------------------------------- access
   The Access tab of Preferences (access.py): which workspace may use what Zero connects, an account, a
   browser's profile (browsersync.js), a connection or a key. Settings (Zero's) connects them and shows a grid, one column per workspace; another
   workspace's Preferences show the same lines with one column, its own, and what it connects for itself.
   The server says what is on where and why a tick cannot change (S.access); nothing here knows the rules.
   Loaded after admin.js, whose helpers (appIcon, appName, webState, connWhere, keyRow…) it uses. */

/* The columns: every workspace, Zero first, or the one workspace. */
const accessSpaces = (w) => w.id === 'zero' ? S.workspaces.filter((x) => !x.under).sort((a, b) => (b.id === 'zero') - (a.id === 'zero')) : [w];
const accessOf = (kind, id) => (S.access[kind + 's'] || {})[id] || { on: [], locked: {} };
/* One tick: a thing in a workspace, or several (the accounts of one identity), ticked together. It changes the
   ones that may change there; it is ticked when they all are, and half-ticked (data-some) when some are. */
function accessCell(kind, ids, w) {
  const on = (id) => accessOf(kind, id).on.includes(w.id);
  const free = ids.filter((id) => !accessOf(kind, id).locked[w.id]);
  const all = ids.length === 1 ? on(ids[0]) : free.length > 0 && free.every(on);
  const why = free.length ? '' : ids.length === 1 ? accessOf(kind, ids[0]).locked[w.id] : 'None of these can be ticked here';
  return `<label class="cell" title="${esc(why || `${all ? 'On' : 'Off'} in ${w.name}`)}"><input type="checkbox" data-access="${kind}" data-ws="${esc(w.id)}" data-ids="${esc(JSON.stringify(free))}" aria-label="${esc(w.name)}" ${all ? 'checked' : ''} ${!all && ids.some(on) ? 'data-some="1"' : ''} ${why ? 'disabled' : ''}></label>`;
}
/* A line: what it is (logo and name), below it its state and its buttons, then its ticks. No ids: no tick. */
const accessRow = (kind, ids, spaces, top, sub = '', cls = '') => `<div class="line grid ${cls}"><div class="what"><div class="top">${top}</div>${sub ? `<div class="sub">${sub}</div>` : ''}</div><span class="cells">${spaces.map((w) => ids.length ? accessCell(kind, ids, w) : '<span class="cell"></span>').join('')}</span></div>`;
/* The lines under the workspaces' names. The names stay at the top while the page scrolls; past the width of the
   page the lines scroll sideways, what they are staying on the left, and the names follow (bindAccessGrids). */
function accessGrid(spaces, rows) {
  if (!rows) return '';
  const one = spaces.length === 1;
  const head = one ? '' : `<div class="gridhead"><div class="line grid names"><span class="what"></span><span class="cells">${spaces.map((w) => `<span class="cell" title="${esc(w.name)}">${esc(w.name)}</span>`).join('')}</span></div></div>`;
  return `<div class="gridbox${one ? ' one' : ''}" style="--n:${spaces.length}">${head}<div class="gridbody">${rows}</div></div>`;
}
function bindAccessGrids(again) {
  $('#main').querySelectorAll('.gridhead + .gridbody').forEach((b) => { b.onscroll = () => { b.previousElementSibling.style.setProperty('--x', -b.scrollLeft + 'px'); }; });
  $('#main').querySelectorAll('[data-access]').forEach((box) => {
    box.indeterminate = !!box.dataset.some;
    box.onchange = async () => {
      try { await api(`/ws/${box.dataset.ws}/access`, 'POST', { kind: box.dataset.access, ids: JSON.parse(box.dataset.ids), on: box.checked }); CMD.lists = {}; }
      catch (err) { alert(err.message); }
      await again();   /* drawn again either way: a tick that was refused goes back */
    };
  });
}

/* ------------------------------------------------------------------ apps */
/* Back from a sign-in page, ask Composio again. Not only the first time: the owner often looks back before the
   sign-in is done (an API key still being typed), and Composio hides the account until it is. So for a while,
   each return to the window asks again. */
const SIGNIN_WATCH = 15 * 60 * 1000;
function afterSignIn(again) {
  const until = Date.now() + SIGNIN_WATCH;
  const look = () => {
    if (Date.now() > until) return window.removeEventListener('focus', look);
    guard(async () => { try { await api('/accounts/refresh', 'POST'); } finally { await again(); } });
  };
  window.addEventListener('focus', look);
}

/* The second line of an account: its state, when it was made, and, where it is managed (Settings, or the
   workspace it belongs to), what can be done with it. */
/* A web app to sign in to again: signed out, or the service asked to check it is you (desktop/readers). */
const resign = (x) => x.web && x.signin && (x.status === 'SIGNED_OUT' || /check it is you/i.test(x.error || ''));
function accountSub(x, manage, zero) {
  if (x.web) return x.home !== 'zero'
    ? `<span class="mu">in ${esc(wsName(x.home))}'s own browser · ${webState(x)}</span><a class="fix" href="#/w/${encodeURIComponent(x.home)}/admin/access">Open its Preferences</a>`
    : `<span class="mu">through the desktop app · ${webState(x)}</span>${manage ? `${resign(x) ? `<button class="fix" data-webapp="${esc(x.app)}" data-url="${esc(x.signin || (WEB_PICKS.find(([s]) => s === x.app) || [])[2] || '')}" title="${DESK ? `Sign in to ${esc(appName(x.app))} again in Zero's browser` : 'Needs the desktop app'}">Sign in again</button>` : ''}${x.status === 'OFF' ? '' : `<button class="fix adv" data-webapp="${esc(x.app)}" data-off="1">Stop</button>`}<button class="fix adv" data-rmweb="${esc(x.app)}">Remove</button>` : ''}`;
  const state = [unfinished(x) ? 'sign-in not finished' : appState(x), x.made ? `${unfinished(x) ? 'started' : 'connected'} ${when(x.made, true)}` : '',
    x.home !== 'zero' ? (zero ? `connected from ${esc(wsName(x.home))}` : 'only here') : '', x.personal ? 'personal: Zero reads its calls' : '',
    !manage && x.status !== 'ACTIVE' ? 'expired: connect it again' : ''].filter(Boolean).join(' · ');
  /* A shared account that no longer works is signed in to again from here too: it keeps its id and its ticks. */
  const buttons = !manage ? (x.status === 'ACTIVE' ? '' : `<button class="fix" data-reapp="${esc(x.id)}" title="Sign in to this account again, in your default browser">Refresh</button>`) : `<button class="fix" data-nameapp="${esc(x.id)}" title="Give it your own label, such as work">Rename</button><button class="fix" data-reapp="${esc(x.id)}" title="Sign in to this account again, in your default browser">Refresh</button>${choosesBrowser() ? `<button class="fix via" data-reapp="${esc(x.id)}" data-via="1" title="Sign in again in another browser" aria-label="Choose the browser">▾</button>` : ''}${x.status === 'ACTIVE' ? '' : `<button class="fix adv" data-rmapp="${esc(x.id)}">Remove</button>`}`;
  return `${state ? `<span class="mu">${state}</span>` : ''}${buttons}`;
}
/* The accounts a page lists, by identity (`group`, from access.py): the accounts of one,
   under its name (even a single one), with a tick for them all; then the ones with no identity. Settings lists every account. A workspace lists
   Zero's and its own; its own web sign-ins have their section (sessions.js), and a recorder is not offered. */
function accountRows(w, zero, spaces) {
  const mine = S.settings.accounts.accounts.filter((x) => zero || (x.home === w.id ? !x.web
    : x.home === 'zero' && (!x.personal || accessOf('account', x.id).on.includes(w.id))));
  const by = {};
  mine.forEach((x) => { (by[x.group] = by[x.group] || []).push(x); });
  const groups = Object.keys(by).filter((g) => g).sort();
  const line = (x) => accessRow('account', [x.id], spaces,
    `${appIcon(x.app, x.app)}<b>${esc(appName(x.app))}</b><span class="mu"${x.web ? '' : ` data-alias="${esc(x.alias || '')}"`}>${esc([x.alias, x.name].filter(Boolean).join(' · '))}</span>`,
    accountSub(x, zero || x.home === w.id, zero));
  const rest = mine.filter((x) => !groups.includes(x.group));
  return groups.map((g) => accessRow('account', by[g].map((x) => x.id), spaces, `<b>${esc(g)}</b><span class="mu">${by[g].length} account${by[g].length > 1 ? 's' : ''}</span>`, '', 'group') + by[g].map(line).join('')).join('')
    + (groups.length && rest.length ? accessRow('account', [], spaces, '<b>Other</b>', '', 'group') : '') + rest.map(line).join('');
}
/* Connecting an account: the usual apps as buttons, any other by name. In Settings it is Zero's, shared by ticks;
   in a workspace's Preferences it is that workspace's own. */
const webBtns = () => WEB_PICKS.map(([slug, name, url]) => `<button type="button" class="appbtn" data-webapp="${slug}" data-url="${esc(url)}" title="${DESK ? `Sign in to ${esc(name)} in Zero's browser` : 'Needs the desktop app'}">${appIcon(slug, name)}<span>${esc(name)}</span></button>`).join('');
function connectForm(zero) {
  return `<div class="appgrid">${PICKS.map(([slug, name]) => `<button type="button" class="appbtn" data-app="${slug}" title="Connect a ${esc(name)} account: opens its sign-in page">${appIcon(slug, name)}<span>${esc(name)}</span></button>`).join('')}${zero ? webBtns() : ''}</div>
      <form class="inline" id="addapp"><span class="appfind"><input class="field" name="app" placeholder="Another app, for example Shopify" aria-label="App" spellcheck="false" autocomplete="off" role="combobox" aria-autocomplete="list" required><div class="cmdmenu appmenu" hidden role="listbox"></div></span><input class="field" name="name" placeholder="Label (optional), for example work" aria-label="Label" autocomplete="off"><button class="pill">Connect</button><button type="button" class="outline" id="refreshapps">Refresh</button></form>`;
}
function appsSection(w, zero, spaces) {
  const a = S.settings.accounts, listed = accessGrid(spaces, accountRows(w, zero, spaces));
  if (!zero) return `<section class="stack" id="apps"><h2>Apps</h2>
      <div>${listed || none(`No account yet. Connect the ones to share in <a href="${settingsTab('access')}">Settings</a>${a.key ? ', or one for this workspace only, below' : ''}.`)}</div>
      ${a.key ? `<h3 class="mu">Connect one for this workspace only</h3>${connectForm(false)}` : ''}
      <div class="note">The agent can act on the accounts that are ticked, and on no other: a mailbox ticked here is out of reach from every other workspace until it is ticked there too. An account connected here is this workspace's own: no other can tick it. To share one, connect it in <a href="${settingsTab('access')}">Settings</a>. A change applies from Main's next turn in each thread.</div></section>
    <section class="stack" id="wsessions" hidden></section>
    <section class="stack" id="wsignins" hidden></section>`;
  const webs = `<div class="appgrid">${webBtns()}</div>`;
  const body = a.key ? `<div>
      <div class="line"><span class="on">Composio user</span><span style="overflow:visible;flex-grow:2"><input class="field" id="appsuser" aria-label="Composio user id" spellcheck="false" autocomplete="off" value="${esc(a.user)}"></span></div>
      ${listed || none('No account yet. Connect one below, or press Refresh if you connected it in Composio.')}</div>
      ${connectForm(true)}`
    : `${listed ? `<div>${listed}</div>` : ''}${webs}<form class="inline" id="appskey"><input class="field" name="value" type="password" placeholder="Composio project API key, ak_…" aria-label="Composio API key" autocomplete="off" style="flex-grow:2" required><button class="pill">Save key</button></form>`;
  const note = a.key
    ? `Click an app to connect an account: it opens the service's own sign-in page; press Refresh once you are through. To add a second account of the same app, type a label first (for example <code>work</code>), then click the app. For one not listed, type its name, pick it from the services Composio supports, and press Connect. A label tells two accounts of one app apart, and lists together the accounts that share it. Accounts are filed in Composio under the user above: change it only to reach accounts connected under another. To replace the key, remove <code>${APPS_KEY}</code> under Keys.`
    : 'Start with the API key of your Composio project, in its Settings, under API Keys: it begins with <code>ak_</code>. A key that begins with <code>ck_</code> is a Connect key, for a single MCP address, and does not work here.';
  return `<section class="stack" id="apps"><h2>Apps</h2>${body}
      <div class="note">Your accounts on outside services: a mailbox, a calendar, a Slack, a shop. They are connected once, here, through Composio. Each column is a workspace: an account is on where it is ticked. A new one is ticked in Zero, and in no other workspace until you tick it there. One connected from a workspace's own Preferences is that workspace's alone. Main never gets the key: in a thread it reaches the accounts ticked for its workspace, and no other. ${note}</div>
      <div class="note">LinkedIn has no API for messages: Swim reads them with your own sign-in, in Zero's browser in the desktop app: once you are signed in there, it starts reading on its own, paced like one person, and sends only the replies you confirm. LinkedIn does not allow this officially: the account carries some risk. WhatsApp is read from WhatsApp Desktop on this Mac, read-only, from its own files: macOS asks once to let Swim read them. A reply opens WhatsApp with its text typed in, and you press Enter.</div></section>
    <section class="stack" id="wsignins" hidden></section>`;
}

/* ------------------------------------------------------------------- the tab */
function accessTab(w, zero) {
  const g = S.settings, spaces = accessSpaces(w), settings = `<a href="${settingsTab('access')}">Settings</a>`;
  const conns = accessGrid(spaces, g.connections.map((c) => accessRow('connection', [c.id], spaces, `<b>${esc(c.name)}</b>`,
    `<span class="mu">${connWhere(c)}${connKeys(c) ? ' · ' + connKeys(c) : ''}</span>${zero ? `<button class="fix adv" data-checkconn="${esc(c.id)}">${CHECKS[c.id] === true ? 'Checking…' : 'Check'}</button><button class="fix adv" data-rmconn="${esc(c.id)}">Remove</button>` : ''}`)
    + (zero ? connCheck(c) : '')).join(''));
  const keys = accessGrid(spaces, g.keys.filter((k) => zero || k.name !== APPS_KEY).map((k) => accessRow('key', [k.name], spaces, `<code>${esc(k.name)}</code>`,
    `<span class="mu">${k.hint ? 'ends in ' + esc(k.hint) : 'saved'}</span>${zero ? `<button class="fix adv hard" data-rmkey="${esc(k.name)}">Remove</button>` : ''}`)).join(''));
  const own = zero && !(w.own_keys || []).length ? '' : `<h3 class="mu">Only ${zero ? 'in Zero' : 'here'}</h3><div>${(w.own_keys || []).map((k) => keyRow(k, 'data-rmown')).join('') || none('None.')}</div>${keyForm('addown')}`;
  if (!zero) return `${appsSection(w, zero, spaces)}
    ${browsersSection(w, zero, spaces)}
    <section class="stack"><h2>Connections</h2><div>${conns || none(`No connections yet. Add them in ${settings}.`)}</div>
      <div class="note">Agents in this workspace can use the connections that are ticked. A change applies from the agent's next turn.</div></section>
    <section class="stack"><h2>Keys</h2><div>${keys || none(`No shared keys yet. Add them in ${settings}.`)}</div>${own}
      <div class="note">Agents here get the ticked keys, and this workspace's own keys, as environment variables. A key of this workspace wins over a shared key with the same name.</div></section>`;
  return `${appsSection(w, zero, spaces)}
    ${browsersSection(w, zero, spaces)}
    <section class="stack"><h2>Connections</h2><div>${conns || none('No connections yet.')}</div>
      ${catalogGrid(g)}
      <form class="inline" id="addconn"><input class="field" name="name" placeholder="Name, for example Composio" aria-label="Connection name" required><input class="field" name="url" placeholder="MCP server address, https://…, or the command that starts it" aria-label="MCP server address or command" spellcheck="false" style="flex-grow:2" required>
        <select class="field" name="key" aria-label="Key to send" style="width:auto;flex:0 1 180px"><option value="">No key</option>${g.keys.map((k) => `<option>${esc(k.name)}</option>`).join('')}</select><button class="pill">Add connection</button></form>
      <div class="note">A connection is an MCP server that agents can use: an address, or a command this computer runs, like <code>npx -y resend-mcp</code>. It is off in every workspace, Zero too, until you tick it in its column. With a key, Swim sends the key's value to a server at an address as a bearer token, and to a command as an environment variable. The agent itself does not get the key.</div></section>
    <section class="stack"><h2>Keys</h2><div>${keys || none('No keys yet.')}</div>
      ${keyForm('addkey')}
      ${own}
      <div class="note">Agents get a key as an environment variable of the same name, only in the workspaces whose column is ticked, Zero too. The Composio key is never given to an agent. Values stay on this computer and are never shown again.</div></section>`;
}

function bindAccess(w, zero, c) {
  const again = c.again, main = $('#main');
  bindAccessGrids(again);
  main.querySelectorAll('[data-rmown]').forEach((b) => { b.onclick = () => guard(async () => { if (!confirm(`Remove the key ${b.dataset.rmown}? Its value cannot be recovered.`)) return; await api(`${c.path}/keys/${encodeURIComponent(b.dataset.rmown)}`, 'DELETE'); await again(); }); });
  if ($('#addown')) $('#addown').onsubmit = (e) => { e.preventDefault(); const f = e.target; guard(async () => { await api(`${c.path}/keys/${encodeURIComponent(f.name.value.trim())}`, 'PUT', { text: f.value.value }); await again(); }); };

  /* Accounts. A listing that fails (a wrong key, no network) still redraws, so what was saved shows. */
  const relist = () => guard(async () => { try { await api('/accounts/refresh', 'POST'); } finally { await again(); } });
  if ($('#refreshapps')) $('#refreshapps').onclick = relist;
  /* Connected from Settings it is Zero's, shared; from a workspace's Preferences it is that workspace's own. */
  const connect = (app) => guard(async () => {
    const { url } = await api('/accounts/connect', 'POST', { app, name: $('#addapp').name.value, home: zero ? '' : w.id });
    outside(url);
    afterSignIn(again);  /* back from the sign-in page: look again */
  });
  if ($('#addapp')) appFind($('#addapp').app, $('#addapp .appmenu'));
  if ($('#addapp')) $('#addapp').onsubmit = (e) => { e.preventDefault(); if (e.target.app.value.trim()) connect(e.target.app.value); else e.target.app.focus(); };
  main.querySelectorAll('[data-app]').forEach((b) => { b.onclick = () => connect(b.dataset.app); });
  /* One account: signed in to again where it is (it keeps its ticks), or removed at Composio. */
  main.querySelectorAll('[data-reapp]').forEach((b) => { b.onclick = () => guard(async () => {
    const via = b.dataset.via ? await chooseBrowser() : undefined;   /* the ▾: which browser, before asking for the page */
    if (via === null) return;
    const { url } = await api(`/accounts/${b.dataset.reapp}/refresh`, 'POST');
    if (!url) return again();
    outside(url, via);
    afterSignIn(again);
  }); });
  /* Rename: the label becomes a field, saved on Enter or on leaving it, put back on Escape. Empty takes the label off. */
  main.querySelectorAll('[data-nameapp]').forEach((b) => { b.onclick = () => {
    const span = b.closest('.line').querySelector('[data-alias]'), was = span.dataset.alias;
    span.innerHTML = `<input class="field" aria-label="Label" placeholder="Label, for example work" autocomplete="off" spellcheck="false" maxlength="40" value="${esc(was)}">`;
    span.style.overflow = 'visible';
    const f = span.firstChild; let done = false;
    const save = (keep) => { if (done) return; done = true;
      guard(async () => { if (keep && f.value.trim() !== was) await api(`/accounts/${b.dataset.nameapp}/alias`, 'PUT', { text: f.value }); await again(); }); };
    f.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); save(true); } else if (e.key === 'Escape') save(false); };
    f.onblur = () => save(true);
    f.focus(); f.select();
  }; });
  main.querySelectorAll('[data-rmapp]').forEach((b) => { b.onclick = () => guard(async () => {
    if (!confirm('Remove this account from Composio? Workspaces that ticked it lose it.')) return;
    await api(`/accounts/${b.dataset.rmapp}`, 'DELETE'); await again(); }); });
  clisPrefs(w.id).catch(() => {});   /* its command-line tools, each with a token of its own: connect.js */
  if (!zero && typeof buildhostPrefs === 'function') buildhostPrefs(w.id).catch(() => {});   /* its build machine: buildhost.js */
  bindBrowsers(w, again).catch(() => {});   /* the owner's browser profiles synced: browsersync.js */
  signinsPrefs(w.id).catch(() => {});   /* the sites it shares with the server's own browser: lock.js */
  if (!zero) return sessionsPrefs(w.id).catch(() => {});   /* its own web sign-ins: sessions.js */

  /* Settings only: what is connected for every workspace. */
  $('#addconn').onsubmit = (e) => { e.preventDefault(); const f = e.target, at = f.url.value.trim(); guard(async () => {
    const where = /^https?:\/\//.test(at) ? { url: at, key: f.key.value } : { command: at, keys: f.key.value ? [f.key.value] : [] };
    await api('/connections', 'POST', { name: f.name.value, ...where }); await again(); }); };
  bindCatalog(again, wsAdmin);
  $('#addkey').onsubmit = (e) => { e.preventDefault(); const f = e.target; guard(async () => { await api(`/keys/${encodeURIComponent(f.name.value.trim())}`, 'PUT', { text: f.value.value }); await again(); }); };
  main.querySelectorAll('[data-checkconn]').forEach((b) => { b.onclick = () => guard(async () => {
    const id = b.dataset.checkconn; CHECKS[id] = true; wsAdmin();
    try { CHECKS[id] = await api(`/connections/${id}/check`, 'POST'); } catch (e) { CHECKS[id] = { ok: false, error: String(e.message || e) }; }
    wsAdmin();
  }); });
  main.querySelectorAll('[data-rmconn]').forEach((b) => { b.onclick = () => guard(async () => { await api(`/connections/${b.dataset.rmconn}`, 'DELETE'); await again(); }); });
  main.querySelectorAll('[data-rmkey]').forEach((b) => { b.onclick = () => guard(async () => { if (!confirm(`Remove the key ${b.dataset.rmkey}? Its value cannot be recovered.`)) return; await api(`/keys/${encodeURIComponent(b.dataset.rmkey)}`, 'DELETE'); await again(); }); });
  if ($('#appskey')) $('#appskey').onsubmit = (e) => { e.preventDefault(); const f = e.target; guard(async () => {
    if (f.value.value.trim().startsWith('ck_')) throw new Error('This is a Connect key (ck_). Swim needs the project API key, which begins with ak_: Composio, your project, Settings, API Keys.');
    await api(`/keys/${APPS_KEY}`, 'PUT', { text: f.value.value }); await relist(); }); };
  if ($('#appsuser')) $('#appsuser').onchange = () => guard(async () => { await api('/accounts/user', 'PUT', { text: $('#appsuser').value }); await relist(); });
  main.querySelectorAll('[data-rmweb]').forEach((b) => { b.onclick = () => guard(async () => {
    if (!confirm(`Remove ${appName(b.dataset.rmweb)}? Swim forgets the messages it read and signs out of it in the desktop app. Workspaces that ticked it lose it.`)) return;
    await api(`/ws/zero/sessions/${b.dataset.rmweb}`, 'DELETE'); await again(); }); });
  /* A web app: switched on in Zero, then signed in to in Zero's own browser; the desktop app reads it from there. */
  main.querySelectorAll('[data-webapp]').forEach((b) => { b.onclick = () => guard(async () => {
    const on = !b.dataset.off;
    if (on && !DESK) throw new Error(`${appName(b.dataset.webapp)} is read through the desktop app: open Swim with swim app, then click it again.`);
    await api(`/ws/zero/sessions/${b.dataset.webapp}/on`, 'POST', { on });
    if (on && b.dataset.url) { if (S.route.wid !== 'zero') go('#/w/zero'); openBrowser(b.dataset.url); }
    await again();
  }); });
}
