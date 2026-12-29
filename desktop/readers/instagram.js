/* Instagram's direct messages, read through the owner's sign-in (sessions.js runs it, in a hidden window on the profile).

   Instagram has no API for a person's inbox: this asks what instagram.com's own page asks (/api/v1/direct_v2/), from a
   page of its own, with its cookies, and only reads. Instagram's chats are not end-to-end encrypted since May 2026, so
   what the page is sent is the text itself.

   A read: who the owner is and the conversations, newest first, down to those already read (90 days back the first
   time), then the messages of each conversation that changed. And `send`: one reply the owner confirmed in Swim, posted
   as instagram.com posts it. A pause between two requests, a cap per read: what is left waits for the next one. Errors
   carry a `kind`: `offline`, `signedout`, `pushback` (a limit, a security check: sessions.js waits longer) or none.
   Message requests (people the owner does not follow) are not read. */
'use strict';

const BASE = 'https://www.instagram.com';
const APP = '936619743392459';   /* the id instagram.com's own page sends */
const DAYS = 90;
const PAGES = 10;    /* pages of conversations at most in one read */
const MOST = 30;     /* conversations whose messages are read in one read */
const GAP = 2500;    /* between two requests, doubled at most at random */

function fail(message, kind) { const e = new Error(message); e.kind = kind; return e; }
const LIMIT = 60 * 1000;
function within(promise, what, ms = LIMIT) {
  let timer;
  return Promise.race([promise, new Promise((_, no) => { timer = setTimeout(() => no(fail(`Instagram: ${what} took too long`, '')), ms); })])
    .finally(() => clearTimeout(timer));
}

async function signedIn(ses) {
  return (await ses.cookies.get({ url: BASE, name: 'sessionid' })).length > 0;
}

/* What an answer's status and address say, as an error, or null. Pure. */
function trouble(r) {
  const text = r.text || '';
  if (/\/accounts\/login/.test(r.url || '') || r.status === 401 || /"login_required"/.test(text)) return fail('Signed out of Instagram', 'signedout');
  if (/\/challenge\//.test(r.url || '') || /"checkpoint_required"|"challenge_required"/.test(text))
    return fail('Instagram asked to check it is you: open Instagram in the browser and sign in again', 'pushback');
  if (r.status === 429 || /"feedback_required"|Please wait a few minutes/.test(text)) return fail(`Instagram asked to slow down (${r.status})`, 'pushback');
  if (!r.status) return fail(`Instagram could not be reached: ${r.error || ''}`, 'offline');
  if (r.status !== 200) return fail(`Instagram answered ${r.status}`, '');
  return null;
}

/* One request from the page, as Instagram's own scripts make it. A `form` makes it a POST. */
async function api(wc, url, form) {
  const r = await within(wc.executeJavaScript(`(async () => {
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    const form = ${JSON.stringify(form || null)};
    try {
      const r = await fetch(${JSON.stringify(url)}, { method: form ? 'POST' : 'GET', credentials: 'include',
        body: form ? new URLSearchParams(form).toString() : undefined,
        headers: { 'X-IG-App-ID': '${APP}', 'X-CSRFToken': m ? m[1] : '', 'X-Requested-With': 'XMLHttpRequest',
          ...(form ? { 'Content-Type': 'application/x-www-form-urlencoded' } : {}) } });
      return { status: r.status, url: r.url, text: await r.text() };
    } catch (e) { return { status: 0, url: '', text: '', error: String(e) }; }
  })()`, true), 'a request');
  const bad = trouble(r);
  if (bad) throw bad;
  try { return JSON.parse(r.text); } catch { throw fail('Instagram answered something that is not JSON', ''); }
}

async function open(wc, url) {
  await within(wc.loadURL(url).catch(() => { /* a redirect aborts the first load */ }), `loading ${url}`);
  const now = wc.getURL();
  if (/\/accounts\/login/.test(now)) throw fail('Signed out of Instagram', 'signedout');
  if (/\/challenge\//.test(now)) throw fail('Instagram asked to check it is you: open Instagram in the browser and sign in again', 'pushback');
}

/* ------------------------------------------------------------------ reading Instagram's answers (pure) */

/* Instagram's times are microseconds since 1970, as a number or a string. */
const iso = (us) => { const n = Number(us); return n ? new Date(Math.floor(n > 1e14 ? n / 1000 : n)).toISOString() : ''; };
const id = (v) => (v === undefined || v === null ? '' : String(v));

function person(u) {
  if (!u) return null;
  const at = u.username || '';
  return { urn: id(u.pk_id || u.pk || u.id), name: u.full_name || at, url: at ? `${BASE}/${at}/` : '', headline: at ? '@' + at : '' };
}

/* The owner, from an inbox answer's `viewer`. */
function viewer(json) {
  return person((json && json.viewer) || {}) || { urn: '', name: '', url: '' };
}

/* The text of one item: its words, else what it is ("[photo]", "[reel share]"). */
function itemText(i) {
  if (i.text) return String(i.text);
  if (i.link && i.link.text) return String(i.link.text);
  if (i.reel_share && i.reel_share.text) return String(i.reel_share.text);
  return i.item_type ? `[${String(i.item_type).replace(/_/g, ' ')}]` : '';
}

/* The conversations of one inbox answer (`inbox.threads`), the owner left out of their people. */
function conversations(json, me) {
  const threads = ((json && json.inbox) || json || {}).threads || [];
  return threads.map((t) => {
    const people = (t.users || []).map(person).filter((p) => p && p.urn && p.urn !== me);
    const last = iso(t.last_activity_at || ((t.items || [])[0] || {}).timestamp);
    return { id: id(t.thread_id), url: `${BASE}/direct/t/${id(t.thread_id)}/`, title: t.is_group ? t.thread_title || '' : '',
      last, unread: t.read_state === 1 ? 1 : 0, people };
  }).filter((c) => c.id && c.last);
}

/* The messages of one thread's answer (`thread.items`, or a thread of the inbox). */
function messages(json, conversation, me, users = []) {
  const t = (json && json.thread) || json || {};
  const by = new Map([...users, ...(t.users || [])].map((u) => [id(u.pk_id || u.pk || u.id), person(u)]));
  return (t.items || []).map((i) => {
    const from = id(i.user_id);
    return { id: id(i.item_id), conversation, date: iso(i.timestamp), from: from === me ? { urn: me, name: '', url: '' } : by.get(from) || { urn: from, name: '', url: '' },
      text: itemText(i), me: !!me && from === me };
  }).filter((m) => m.id && m.date && m.text);
}

/* ------------------------------------------------------------------ a read */

const INBOX = (cursor) => `${BASE}/api/v1/direct_v2/inbox/?persistentBadging=true&folder=&limit=20&thread_message_limit=1${cursor ? '&cursor=' + encodeURIComponent(cursor) : ''}`;
const THREAD = (tid) => `${BASE}/api/v1/direct_v2/threads/${encodeURIComponent(tid)}/?limit=20`;

async function read(wc, state, { pause }) {
  const wait = () => pause(GAP);
  state = { known: {}, ...state };
  await open(wc, BASE + '/robots.txt');   /* a light page of Instagram's own, from which to ask */
  const floor = state.filled ? '' : new Date(Date.now() - DAYS * 864e5).toISOString();
  const convs = new Map(), users = [];
  let me = null, cursor = '';
  for (let page = 0; page < PAGES; page++) {
    if (page) await wait();
    const json = await api(wc, INBOX(cursor));
    if (!me) me = viewer(json);
    if (!me.urn) throw fail('Could not tell who is signed in to Instagram', '');
    const got = conversations(json, me.urn).filter((c) => !convs.has(c.id));
    for (const t of (json.inbox || {}).threads || []) users.push(...(t.users || []));
    got.forEach((c) => convs.set(c.id, c));
    const oldest = got.reduce((a, c) => (!a || c.last < a ? c.last : a), '');
    const reached = got.some((c) => state.known[c.id] && state.known[c.id] >= c.last);
    const inbox = json.inbox || {};
    if (!got.length || reached || !inbox.has_older || !inbox.oldest_cursor || (floor ? oldest < floor : state.filled)) break;
    cursor = inbox.oldest_cursor;
  }
  const changed = [...convs.values()].filter((c) => (!floor || c.last >= floor) && state.known[c.id] !== c.last)
    .sort((a, b) => (a.last < b.last ? 1 : -1));
  const out = [];
  for (const c of changed.slice(0, MOST)) {
    await wait();
    out.push(...messages(await api(wc, THREAD(c.id)), c.id, me.urn, users));
    state.known[c.id] = c.last;
  }
  if (changed.length <= MOST) state.filled = true;
  return { me, conversations: [...convs.values()], messages: out, state };
}

/* One reply, into a conversation, as the direct page sends it. */
async function send(wc, state, item, { pause }) {
  await open(wc, BASE + '/robots.txt');
  await pause(1500);
  const token = require('crypto').randomUUID();
  await api(wc, `${BASE}/api/v1/direct_v2/threads/broadcast/text/`, {
    action: 'send_item', client_context: token, mutation_token: token, text: item.text, thread_ids: JSON.stringify([item.conversation]) });
}

module.exports = { cookie: 'sessionid', signedIn, read, send, conversations, messages, viewer, trouble, iso };
