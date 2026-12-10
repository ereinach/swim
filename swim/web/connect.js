'use strict';
/* Connecting an outside service where it is needed (swim/connect.py, swim/clis.py). One row per thing, whatever its kind
   (`CONN_KINDS`: a command-line tool, an MCP server of the catalog, an account on an app), drawn the same in two places:
   - a `connect` card of a reply: the agent asks for what its workspace lacks, the owner connects it in the thread, and
     once all of it is connected the agent is told in a message and carries on;
   - "Command-line tools" in a workspace's Preferences, under Access: every tool, with its token there or not.
   What is connected is asked of the server when a row is drawn (kept 20 seconds), never kept on the message.
   It uses, when it draws, the helpers of blocks.js (bkey, live, answer) and admin.js (appIcon; not on the phone). */
const CONN = { got: {}, at: {}, open: {}, asking: {}, note: {} };   /* by workspace and thing: `wid|ask` */
const connId = (wid, ask) => `${wid}|${ask}`;
const connIcon = (it) => (typeof appIcon === 'function' ? appIcon(it.icon || it.id, it.name || it.id) : '');
const connLink = (url, text) => (url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${text}</a>` : '');

/* What each kind shows once connected (`on`), and the form that connects it (`form`). Another kind is another entry. */
const CONN_KINDS = {
  cli: {
    label: 'Command-line tool',
    on: (it) => {
      const c = it.checked, said = c && c.line ? `<span class="${c.ok === false ? 'bad' : 'mu'}">${esc(c.line)}</span>` : '';
      return `${said}<button type="button" class="pill" data-conncheck>Check</button><button type="button" class="pill" data-connopen>${CONN.open[connId(it.ws, it.ask)] ? 'Close' : 'Change'}</button>`;
    },
    form: (it, id) => {
      const pick = CONN.open[id] && CONN.open[id] !== true ? CONN.open[id] : it.keys[0].name, k = it.keys.find((x) => x.name === pick) || it.keys[0];
      const kinds = it.keys.length > 1 ? `<select class="field" data-connkey aria-label="Kind of token" style="width:auto;flex:0 1 auto">${it.keys.map((x) => `<option value="${esc(x.name)}" ${x.name === k.name ? 'selected' : ''}>${esc(x.label)}</option>`).join('')}</select>` : `<input type="hidden" data-connkey value="${esc(k.name)}">`;
      return `<form class="inline" data-connform>${kinds}<input class="field" type="password" name="value" placeholder="${esc(k.label)} (${esc(k.name)})" aria-label="${esc(k.label)}" autocomplete="off" required><button class="pill yes">Save</button></form>
        <div class="note">${esc(k.about)} ${connLink(k.url, 'Make one')}${k.url ? '.' : ''} It is kept as this workspace's own key, on this computer: only the agents here get it, and no other workspace does.${k.checks ? '' : ' No command can check this kind of token: it shows at its first use.'}</div>${it.connected ? `<div class="inline">${it.shared ? `<span class="mu">It runs on the shared key <code>${esc(it.key)}</code>, ticked for this workspace under Keys.</span>` : '<button type="button" class="pill" data-connoff>Disconnect</button>'}</div>` : ''}`;
    },
    lacks: (it) => (it.installed ? '' : `<div class="note"><code>${esc(it.command)}</code> is not installed on this computer${it.install ? `: <code>${esc(it.install)}</code>` : ''}. ${connLink(it.docs, 'How it works')}</div>`),
  },
  service: {
    label: 'MCP server',
    on: () => '<span class="mu">On in this workspace.</span>',
    form: (it, id) => {
      const n = Number(CONN.open[id] === true ? 0 : CONN.open[id]) || 0, r = it.routes[n] || it.routes[0];
      const via = { remote: 'Remote server', local: 'Runs on this computer' };
      if (it.added) return '<form class="inline" data-connform><span class="mu">Added in Settings already.</span><button class="pill yes">Switch on here</button></form>';
      const pick = it.routes.length > 1 ? `<select class="field" data-connroute aria-label="How to reach it" style="width:auto;flex:0 1 auto">${it.routes.map((x, k) => `<option value="${k}" ${k === n ? 'selected' : ''}>${via[x.via] || x.via}</option>`).join('')}</select>` : '';
      const notes = [r.note ? esc(r.note) : '', r.missing.length ? `Not found on this computer: <code>${r.missing.map(esc).join('</code>, <code>')}</code>.` : '', connLink(r.docs, 'How it works')].filter(Boolean).join(' ');
      return `<form class="inline" data-connform>${pick}${r.need.map((k) => `<input class="field" type="password" name="${esc(k)}" placeholder="${esc(k)}" aria-label="${esc(k)}" autocomplete="off" required>`).join('')}<button class="pill yes">Add</button></form>${notes ? `<div class="note">${notes}</div>` : ''}`;
    },
  },
  app: {
    label: 'App',
    on: () => '<span class="mu">Its account is on in this workspace.</span>',
    form: (it) => {
      if (!it.ready) return '<div class="note">Apps are connected through Composio, and its key is not saved yet: add it in <a href="#/w/zero/admin/access">Settings</a>, under Apps, then come back.</div>';
      return `<div class="inline">${it.accounts.map((a) => `<button type="button" class="pill yes" data-connacct="${esc(a.id)}">Use ${esc(a.label)}</button>`).join('')}<button type="button" class="pill ${it.accounts.length ? '' : 'yes'}" data-connsign>${it.accounts.length ? 'Sign in to another account' : 'Sign in'}</button></div>
        <div class="note">${it.accounts.length ? 'An account you have already is switched on here. ' : ''}Signing in opens the service's own page; the account is then this workspace's own.</div>`;
    },
  },
};

/* One thing: its line, and under it the form while it is open. `why` is the agent's reason (a card) or nothing (Preferences). */
function connRow(wid, ask, why) {
  const id = connId(wid, ask), it = CONN.got[id], open = CONN.open[id], note = CONN.note[id];
  const wrap = (cls, inner) => `<div class="conn ${cls}" data-conn="${esc(ask)}" data-connws="${esc(wid)}" data-connwhy="${esc(why || '')}">${inner}</div>`;
  if (!it) return wrap('', `<div class="line"><span class="on">${esc(ask)}</span><span class="mu">Looking…</span></div>`);
  const kind = CONN_KINDS[it.kind];
  if (!kind) return wrap('', `<div class="line"><span class="on">${esc(ask)}</span><span class="bad">${esc(it.error || 'Swim does not know this one.')}</span></div>`);
  const busy = CONN.asking[id];
  const acts = it.connected ? `<span class="ok">Connected</span>${kind.on(it)}` : `<button type="button" class="pill ${open ? '' : 'yes'}" data-connopen>${open ? 'Close' : 'Connect'}</button>`;
  return wrap(`${it.connected ? 'on' : ''} ${busy ? 'busy' : ''}`, `<div class="line">${connIcon(it)}<span class="on">${esc(it.name)}</span><span class="mu what">${esc(why || it.about || kind.label)}</span><span class="acts">${busy ? '<span class="mu">Working…</span>' : acts}</span></div>
    ${kind.lacks ? kind.lacks(it) : ''}${open && !busy ? kind.form(it, id) : ''}${note ? `<div class="note bad">${esc(note)}</div>` : ''}`);
}

/* Ask the server how things stand, then draw again every row of them that is on screen. */
async function connLoad(wid, asks) {
  const want = asks.filter((a) => !(Date.now() - (CONN.at[connId(wid, a)] || 0) < 20000));
  if (!want.length) return;
  want.forEach((a) => { CONN.at[connId(wid, a)] = Date.now(); });
  try {
    const { items } = await api(`/ws/${wid}/connect?ids=${encodeURIComponent(want.join(','))}`);
    items.forEach((it) => { CONN.got[connId(wid, it.ask)] = { ...it, ws: wid }; });
  } catch (e) { want.forEach((a) => { CONN.got[connId(wid, a)] = { kind: '', id: a, error: String(e.message || e) }; }); }
  want.forEach((a) => connDraw(wid, a));
}
function connDraw(wid, ask) {
  document.querySelectorAll('[data-conn]').forEach((el) => {
    if (el.dataset.conn === ask && el.dataset.connws === wid) el.outerHTML = connRow(wid, ask, el.dataset.connwhy);
  });
}

/* ----------------------------------------------------------- the card of a reply */
function connectCard(t, m, i) {
  const wid = S.route.wid, asks = m.connect.map((c) => c.id), on = live(t, i);
  setTimeout(() => connLoad(wid, asks), 0);   /* after this draw is on the page */
  return `<div class="block card connect ${on ? '' : 'asked'}" data-connectcard data-block="${esc(bkey(t, m))}" ${on ? 'data-live="1"' : ''} role="group" aria-label="Services to connect">
    <div class="lab">To connect</div>${m.connect.map((c) => connRow(wid, c.id, c.why)).join('')}
    ${on ? '<div class="inline"><button type="button" class="pill" data-conngo>Carry on with what is connected</button><span class="mu">Once all are connected, the agent is told by itself.</span></div>' : ''}</div>`;
}
/* Tell the agent what is connected now, as the owner's message: by itself once nothing is left, or on the owner's click. */
function connTell(card, forced) {
  if (!card || !card.dataset.live) return;
  const rows = [...card.querySelectorAll('[data-conn]')].map((el) => CONN.got[connId(el.dataset.connws, el.dataset.conn)] || { name: el.dataset.conn });
  const yes = rows.filter((r) => r.connected).map((r) => r.name), no = rows.filter((r) => !r.connected).map((r) => r.name);
  if (no.length && !forced) return;
  const text = (yes.length ? `Connected for this workspace: ${yes.join(', ')}.` : 'Nothing is connected.') + (no.length ? ` Not connected: ${no.join(', ')}.` : '') + ' Carry on.';
  guard(() => answer(text, card.querySelector('[data-conngo]')));
}

/* --------------------------------------------------------------------- clicks */
async function connDo(el, body, then) {
  const row = el.closest('[data-conn]'), wid = row.dataset.connws, ask = row.dataset.conn, id = connId(wid, ask);
  const card = () => { const r = [...document.querySelectorAll('[data-conn]')].find((x) => x.dataset.conn === ask && x.dataset.connws === wid && x.closest('[data-connectcard][data-live]')); return r && r.closest('[data-connectcard]'); };
  CONN.asking[id] = true; CONN.note[id] = ''; connDraw(wid, ask);
  try {
    const it = await then(wid, ask, body);
    CONN.got[id] = { ...it, ask, ws: wid }; CONN.at[id] = Date.now();
    if (it.connected) CONN.open[id] = false;
    if (it.url) {   /* an app's sign-in page: look again each time the owner comes back to the window, for a while */
      (typeof outside === 'function' ? outside : (u) => window.open(u, '_blank', 'noopener'))(it.url);
      const until = Date.now() + 15 * 60 * 1000;
      const look = async () => {
        if (Date.now() > until || (CONN.got[id] || {}).connected) return window.removeEventListener('focus', look);
        try { await api('/accounts/refresh', 'POST'); } catch (e) { /* asked again at the next look */ }
        CONN.at[id] = 0; await connLoad(wid, [ask]);
        if ((CONN.got[id] || {}).connected) connTell(card());
      };
      window.addEventListener('focus', look);
    }
  } catch (e) { CONN.note[id] = String(e.message || e); }
  CONN.asking[id] = false; connDraw(wid, ask);
  if ((CONN.got[id] || {}).connected) connTell(card());
}
const connPost = (wid, ask, body) => api(`/ws/${wid}/connect`, 'POST', { id: ask, ...body });

document.addEventListener('click', (e) => {
  const x = e.target.closest('[data-connopen], [data-conncheck], [data-connoff], [data-connacct], [data-connsign], [data-conngo]');
  if (!x || x.disabled) return;
  if (x.matches('[data-conngo]')) return connTell(x.closest('[data-connectcard]'), true);
  const row = x.closest('[data-conn]'), wid = row.dataset.connws, ask = row.dataset.conn, id = connId(wid, ask), it = CONN.got[id] || {};
  if (x.matches('[data-connopen]')) { CONN.open[id] = !CONN.open[id]; CONN.note[id] = ''; return connDraw(wid, ask); }
  if (x.matches('[data-conncheck]')) return connDo(x, {}, () => api(`/ws/${wid}/clis/${it.id}/check`, 'POST'));
  if (x.matches('[data-connoff]')) { if (confirm(`Disconnect ${it.name} from this workspace? Its token is removed and cannot be recovered.`)) connDo(x, {}, () => api(`/ws/${wid}/clis/${it.id}`, 'DELETE')); return; }
  if (x.matches('[data-connacct]')) return connDo(x, { account: x.dataset.connacct }, connPost);
  if (x.matches('[data-connsign]')) return connDo(x, {}, connPost);
});
document.addEventListener('change', (e) => {
  const x = e.target.closest('select[data-connkey], select[data-connroute]');
  if (!x) return;
  const row = x.closest('[data-conn]');
  CONN.open[connId(row.dataset.connws, row.dataset.conn)] = x.value; connDraw(row.dataset.connws, row.dataset.conn);
});
document.addEventListener('submit', (e) => {
  const f = e.target.closest('form[data-connform]');
  if (!f) return;
  e.preventDefault();
  const key = f.querySelector('[data-connkey]'), route = f.querySelector('[data-connroute]');
  const typed = Object.fromEntries([...f.querySelectorAll('input[type=password]')].map((x) => [x.name, x.value]));
  connDo(f, key ? { key: key.value, value: typed.value } : { route: route ? Number(route.value) : 0, keys: typed }, connPost);
});

/* ------------------------------------------------- Preferences: command-line tools */
async function clisPrefs(wid) {
  const first = document.querySelector('#main #apps');
  if (!first) return;
  let box = document.querySelector('#wclis');
  if (!box) { box = document.createElement('section'); box.className = 'stack'; box.id = 'wclis'; first.parentNode.appendChild(box); }
  const { items } = await api(`/ws/${wid}/connect`);
  items.forEach((it) => { CONN.got[connId(wid, it.ask)] = { ...it, ws: wid }; CONN.at[connId(wid, it.ask)] = Date.now(); });
  box.innerHTML = `<h2>Command-line tools</h2><div>${items.map((it) => connRow(wid, it.ask, '')).join('')}</div>
    <div class="note">Programs the agents here run from their shell. Each needs a token of this workspace's own: your own login on this computer (<code>railway login</code>, <code>gh auth login</code>) is never given to an agent, here or anywhere. Without a token the tool refuses to run for them, and an agent that needs one asks for it in its thread. Swim only ever runs a tool's read-only check, to say whose the token is. A change applies from the agent's next turn.</div>`;
}
