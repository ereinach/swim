/* X's direct messages, read through the owner's sign-in (sessions.js runs it, in a hidden window on the profile).

   X's API for a person's messages is paid: this asks what x.com's own page asks (/i/api/1.1/dm/), from a page of its
   own, with its cookies, and only reads. It reaches the messages X keeps in clear (every DM from before X's Chat, and
   the conversations not encrypted since); the encrypted ones of X's Chat are not readable this way and are not shown.

   A read: the inbox's conversations, newest first, down to those already read (90 days back the first time), then the
   messages of each conversation that changed. And `send`: one reply the owner confirmed in Swim, posted as x.com posts
   it. A pause between two requests, a cap per read. Errors carry a `kind`: `offline`, `signedout`, `pushback` or none. */
'use strict';

const BASE = 'https://x.com';
/* The token x.com's own page sends with every request (the web app's, the same for everyone): what lets the page's
   requests through, with the owner's cookies saying who it is. */
const BEARER = 'AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA';
const DAYS = 90;
const PAGES = 10;
const MOST = 30;
const GAP = 2500;
const PARAMS = 'include_groups=true&dm_users=true&include_conversation_info=true&supports_reactions=true&ext=mediaColor';

function fail(message, kind) { const e = new Error(message); e.kind = kind; return e; }
const LIMIT = 60 * 1000;
function within(promise, what, ms = LIMIT) {
  let timer;
  return Promise.race([promise, new Promise((_, no) => { timer = setTimeout(() => no(fail(`X: ${what} took too long`, '')), ms); })])
    .finally(() => clearTimeout(timer));
}

async function signedIn(ses) {
  return (await ses.cookies.get({ url: BASE, name: 'auth_token' })).length > 0;
}

/* The owner's id, from the `twid` cookie (`u=123`, written `u%3D123`). Pure. */
const meOf = (twid) => (decodeURIComponent(String(twid || '')).match(/u=(\d+)/) || [])[1] || '';

function trouble(r) {
  const text = r.text || '';
  if (r.status === 401 || /\/i\/flow\/login|\/login/.test(r.url || '')) return fail('Signed out of X', 'signedout');
  if (r.status === 429) return fail('X asked to slow down (429)', 'pushback');
  if (r.status === 403 && /"code":\s*(326|64|88)/.test(text)) return fail('X asked to check it is you: open X in the browser and sign in again', 'pushback');
  if (!r.status) return fail(`X could not be reached: ${r.error || ''}`, 'offline');
  if (r.status !== 200) return fail(`X answered ${r.status}`, '');
  return null;
}

async function api(wc, url, body) {
  const r = await within(wc.executeJavaScript(`(async () => {
    const m = document.cookie.match(/ct0=([^;]+)/);
    const body = ${JSON.stringify(body ? JSON.stringify(body) : null)};
    try {
      const r = await fetch(${JSON.stringify(url)}, { method: body ? 'POST' : 'GET', credentials: 'include', body: body || undefined,
        headers: { authorization: 'Bearer ${BEARER}', 'x-csrf-token': m ? m[1] : '', 'x-twitter-active-user': 'yes',
          'x-twitter-auth-type': 'OAuth2Session', 'x-twitter-client-language': 'en', ...(body ? { 'content-type': 'application/json' } : {}) } });
      return { status: r.status, url: r.url, text: await r.text() };
    } catch (e) { return { status: 0, url: '', text: '', error: String(e) }; }
  })()`, true), 'a request');
  const bad = trouble(r);
  if (bad) throw bad;
  try { return JSON.parse(r.text); } catch { throw fail('X answered something that is not JSON', ''); }
}

async function open(wc, url) {
  await within(wc.loadURL(url).catch(() => { /* a redirect aborts the first load */ }), `loading ${url}`);
  if (/\/i\/flow\/login|\/login/.test(wc.getURL())) throw fail('Signed out of X', 'signedout');
}

/* ------------------------------------------------------------------ reading X's answers (pure) */

const iso = (ms) => { const n = Number(ms); return n ? new Date(n).toISOString() : ''; };
const after = (a, b) => { try { return BigInt(a || 0) > BigInt(b || 0); } catch { return false; } };

function person(u) {
  if (!u) return null;
  const at = u.screen_name || '';
  return { urn: String(u.id_str || u.id || ''), name: u.name || at, url: at ? `${BASE}/${at}` : '', headline: at ? '@' + at : '' };
}

/* The timeline of an answer: the inbox's first state, a page of it, or one conversation's. */
const timeline = (json) => (json && (json.inbox_initial_state || json.inbox_timeline || json.conversation_timeline)) || {};

function conversations(json, me) {
  const t = timeline(json), users = t.users || {};
  return Object.values(t.conversations || {}).map((c) => {
    const people = (c.participants || []).map((p) => String(p.user_id)).filter((u) => u && u !== me).map((u) => person(users[u]) || { urn: u, name: '', url: '', headline: '' });
    return { id: String(c.conversation_id || ''), url: `${BASE}/messages/${c.conversation_id}`, title: c.type === 'GROUP_DM' ? c.name || '' : '',
      last: iso(c.sort_timestamp), unread: after(c.sort_event_id, c.last_read_event_id) ? 1 : 0, people };
  }).filter((c) => c.id && c.last);
}

function messages(json, me, known = {}) {
  const t = timeline(json), users = { ...known, ...(t.users || {}) };
  return (t.entries || []).map((e) => e.message).filter(Boolean).map((m) => {
    const d = m.message_data || {}, from = String(d.sender_id || '');
    return { id: String(m.id || d.id || ''), conversation: String(m.conversation_id || ''), date: iso(m.time || d.time),
      from: person(users[from]) || { urn: from, name: '', url: '' }, text: String(d.text || ''), me: !!me && from === me };
  }).filter((m) => m.id && m.conversation && m.date && m.text);
}

/* ------------------------------------------------------------------ a read */

async function read(wc, state, { pause }) {
  const wait = () => pause(GAP);
  state = { known: {}, ...state };
  await open(wc, BASE + '/robots.txt');   /* a light page of X's own, from which to ask */
  const me = { urn: meOf(((await wc.session.cookies.get({ url: BASE, name: 'twid' }))[0] || {}).value), name: '', url: '' };
  if (!me.urn) throw fail('Could not tell who is signed in to X', '');
  const floor = state.filled ? '' : new Date(Date.now() - DAYS * 864e5).toISOString();
  const convs = new Map(), users = {};
  let json = await api(wc, `${BASE}/i/api/1.1/dm/inbox_initial_state.json?${PARAMS}`);
  for (let page = 0; page < PAGES; page++) {
    const t = timeline(json);
    Object.assign(users, t.users || {});
    const got = conversations(json, me.urn).filter((c) => !convs.has(c.id));
    got.forEach((c) => convs.set(c.id, c));
    const oldest = got.reduce((a, c) => (!a || c.last < a ? c.last : a), '');
    const reached = got.some((c) => state.known[c.id] && state.known[c.id] >= c.last);
    const trusted = (t.inbox_timelines && t.inbox_timelines.trusted) || t;
    if (!got.length || reached || trusted.status !== 'HAS_MORE' || !trusted.min_entry_id || (floor ? oldest < floor : state.filled)) break;
    await wait();
    json = await api(wc, `${BASE}/i/api/1.1/dm/inbox_timeline/trusted.json?max_id=${encodeURIComponent(trusted.min_entry_id)}&${PARAMS}`);
  }
  const u = users[me.urn];
  if (u) Object.assign(me, { name: u.name || '', url: u.screen_name ? `${BASE}/${u.screen_name}` : '' });
  const changed = [...convs.values()].filter((c) => (!floor || c.last >= floor) && state.known[c.id] !== c.last)
    .sort((a, b) => (a.last < b.last ? 1 : -1));
  const out = [];
  for (const c of changed.slice(0, MOST)) {
    await wait();
    out.push(...messages(await api(wc, `${BASE}/i/api/1.1/dm/conversation/${encodeURIComponent(c.id)}.json?${PARAMS}`), me.urn, users));
    state.known[c.id] = c.last;
  }
  if (changed.length <= MOST) state.filled = true;
  return { me, conversations: [...convs.values()], messages: out, state };
}

/* One reply, into a conversation, as x.com sends it. */
async function send(wc, state, item, { pause }) {
  await open(wc, BASE + '/robots.txt');
  await pause(1500);
  await api(wc, `${BASE}/i/api/1.1/dm/new2.json?${PARAMS}`, {
    conversation_id: item.conversation, recipient_ids: false, request_id: require('crypto').randomUUID(), text: item.text,
    cards_platform: 'Web-12', include_cards: 1, include_quote_count: true, dm_users: false });
}

module.exports = { cookie: 'auth_token', signedIn, read, send, conversations, messages, meOf, trouble, iso };
