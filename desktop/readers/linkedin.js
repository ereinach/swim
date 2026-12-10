/* LinkedIn's messages, read through the owner's sign-in (sessions.js runs it, in a hidden window on the profile).

   LinkedIn has no API for a person's inbox: this asks what linkedin.com itself asks, from a page of its own,
   with its cookies, and only reads. Its queries are named by an id that changes when LinkedIn ships: the
   reader learns them from the page's scripts (`learn`), once, and again when one stops working.

   A read: who the owner is, then the conversations, newest first, down to those already read (90 days back the
   first time), then the messages of each conversation that changed. And `send`: one reply the owner confirmed in
   Swim, posted as linkedin.com posts it. A pause between two requests, a cap per
   read: what is left waits for the next one. Errors carry a `kind`: `offline` (the network, not said), `signedout`, `pushback` (a limit, a
   security check: sessions.js waits longer) or none. */
'use strict';

const BASE = 'https://www.linkedin.com';
const DAYS = 90;            /* how far back the first read goes */
const PAGES = 15;           /* pages of conversations at most in one read */
const MOST = 30;            /* conversations whose messages are read in one read; the rest wait for the next */
const GAP = 2500;           /* between two requests, doubled at most at random */
/* LinkedIn's queries, by the name its scripts give them, and their ids when last seen (2026-11-16): used only
   when the page gives none. */
const NAMES = { conversations: 'find-conversations-by-category', messages: 'sync-messages' };
const KNOWN = { conversations: 'messengerConversations.2c3a2692a54a7f639492597d66214aeb', messages: 'messengerMessages.b88ffdf26effae7a346a4df9ee0e764c' };
const GRAPH = BASE + '/voyager/api/voyagerMessagingGraphQL/graphql';

function fail(message, kind) { const e = new Error(message); e.kind = kind; return e; }
/* A step that never ends (a page that stops loading, a script lost when the page moved on) fails instead, named. */
const LIMIT = 60 * 1000;
function within(promise, what, ms = LIMIT) {
  let timer;
  return Promise.race([promise, new Promise((_, no) => { timer = setTimeout(() => no(fail(`LinkedIn: ${what} took too long`, '')), ms); })])
    .finally(() => clearTimeout(timer));
}

async function signedIn(ses) {
  return (await ses.cookies.get({ url: BASE, name: 'li_at' })).length > 0;
}

/* One request from the page, as LinkedIn's own scripts make it. */
async function api(wc, url) {
  const r = await within(wc.executeJavaScript(`(async () => {
    const m = document.cookie.match(/JSESSIONID="?([^";]+)/);
    try {
      const r = await fetch(${JSON.stringify(url)}, { credentials: 'include', headers: {
        'csrf-token': m ? m[1] : '', accept: 'application/vnd.linkedin.normalized+json+2.1', 'x-restli-protocol-version': '2.0.0' } });
      return { status: r.status, url: r.url, text: r.ok ? await r.text() : '' };
    } catch (e) { return { status: 0, url: '', text: '', error: String(e) }; }
  })()`, true), 'a request');
  if (/\/(checkpoint|authwall)/.test(r.url)) throw fail('LinkedIn asked to check it is you: open LinkedIn in the browser and sign in again', 'pushback');
  if (/\/(login|uas\/login)/.test(r.url) || r.status === 401) throw fail('Signed out of LinkedIn', 'signedout');
  if (r.status === 429 || r.status === 999) throw fail(`LinkedIn asked to slow down (${r.status})`, 'pushback');
  if (!r.status) throw fail(`LinkedIn could not be reached: ${r.error}`, 'offline');
  if (r.status !== 200) throw fail(`LinkedIn answered ${r.status}`, r.status === 400 || r.status === 500 ? 'stale' : '');
  return JSON.parse(r.text);
}

async function open(wc, url) {
  await within(wc.loadURL(url).catch(() => { /* a redirect aborts the first load */ }), `loading ${url}`);
  const now = wc.getURL();
  if (/\/(login|uas\/login|authwall)/.test(now)) throw fail('Signed out of LinkedIn', 'signedout');
  if (/\/checkpoint/.test(now)) throw fail('LinkedIn asked to check it is you: open LinkedIn in the browser and sign in again', 'pushback');
}

/* The query ids, from the page: the feed's scripts name each query (`id:"messengerMessages.<hash>",…,name:"sync-messages"`).
   They are read here rather than from the page, which may not fetch another site's files. Loading the feed opens no
   conversation, so nothing is marked read. */
async function learn(wc, pause) {
  await open(wc, BASE + '/feed/');
  const found = {}, read = new Set();
  for (let i = 0; i < 10 && !(found.conversations && found.messages); i++) {
    await pause(1500);
    const urls = [];   /* the messaging box is a frame of its own, with its own scripts */
    for (const frame of wc.mainFrame.framesInSubtree) {
      urls.push(...await within(frame.executeJavaScript(`performance.getEntriesByType('resource')
        .filter((e) => !['img', 'css'].includes(e.initiatorType)).map((e) => e.name).concat([...document.scripts].map((s) => s.src))
        .filter((u) => /^https:\\/\\/static\\.licdn\\.com\\//.test(u))`, true), 'listing its scripts').catch(() => []));
    }
    for (const u of urls.filter((u) => !read.has(u))) {
      read.add(u);
      const text = await within(wc.session.fetch(u).then((r) => (/script/.test(r.headers.get('content-type') || '') ? r.text() : '')), 'reading a script').catch(() => '');
      for (const [key, name] of Object.entries(NAMES)) {
        const m = text.match(new RegExp(`id:"(messenger[A-Za-z]+\\.[0-9a-f]{32})",typeName:"[^"]*",name:"${name}"`));
        if (m) found[key] = m[1];
      }
      if (found.conversations && found.messages) break;
    }
  }
  return { ...KNOWN, ...found };
}

/* ------------------------------------------------------------------ reading LinkedIn's answers */

/* Every object of an answer, by its urn: LinkedIn sends them nested, or flat in `included` with `*field` pointing at them. */
function index(json) {
  const by = new Map();
  const walk = (v) => {
    if (Array.isArray(v)) return v.forEach(walk);
    if (!v || typeof v !== 'object') return;
    if (typeof v.entityUrn === 'string' && !by.has(v.entityUrn)) by.set(v.entityUrn, v);
    Object.values(v).forEach(walk);
  };
  walk(json);
  return by;
}
const deref = (by, o, field) => {
  if (!o) return null;
  const v = o[field] !== undefined ? o[field] : o['*' + field];
  if (typeof v === 'string') return by.get(v) || null;
  if (Array.isArray(v)) return v.map((x) => (typeof x === 'string' ? by.get(x) : x)).filter(Boolean);
  return v || null;
};
const txt = (v) => (v && typeof v === 'object' ? v.text || '' : v || '');
const iso = (ms) => (ms ? new Date(Number(ms)).toISOString() : '');
const threadOf = (urn) => (String(urn).match(/,(2-[^)]+)\)/) || [])[1] || '';

function person(by, p) {
  if (!p) return null;
  const m = (deref(by, p, 'participantType') || {}).member || {};
  const urn = p.hostIdentityUrn || String(p.entityUrn || '').replace(/^urn:li:msg_messagingParticipant:/, '');
  const name = [txt(m.firstName), txt(m.lastName)].filter(Boolean).join(' ') || txt((p.participantType || {}).organization && p.participantType.organization.name);
  return { urn, name, url: m.profileUrl || '', headline: txt(m.headline) };
}

function conversations(json, me) {
  const by = index(json), out = [];
  for (const [urn, c] of by) {
    if (!urn.startsWith('urn:li:msg_conversation:')) continue;
    const people = (deref(by, c, 'conversationParticipants') || []).map((p) => person(by, p)).filter((p) => p && p.urn !== me);
    const id = threadOf(urn);
    out.push({ id: urn, url: c.conversationUrl || (id ? `${BASE}/messaging/thread/${id}/` : ''), title: txt(c.title) || txt(c.headlineText),
      last: iso(c.lastActivityAt), unread: Number(c.unreadCount || 0), people, category: (c.categories || [])[0] || '' });
  }
  return out.filter((c) => c.last);
}

function messages(json, conversation, me) {
  const by = index(json), out = [];
  for (const [urn, m] of by) {
    if (!urn.startsWith('urn:li:msg_message:')) continue;
    const from = person(by, deref(by, m, 'sender') || deref(by, m, 'actor'));
    out.push({ id: urn, conversation, date: iso(m.deliveredAt), from: from || { urn: '', name: '', url: '' },
      text: txt(m.body), me: !!from && from.urn === me });
  }
  return out.filter((m) => m.date && (m.text || m.from.urn));
}

/* ------------------------------------------------------------------ a read */

/* A urn inside a query's variables, as LinkedIn's scripts write it: its brackets too. */
const urn = (u) => encodeURIComponent(u).replace(/\(/g, '%28').replace(/\)/g, '%29');
const query = (id, vars) => `${GRAPH}?queryId=${id}&variables=(${vars})`;

/* A query LinkedIn no longer takes: its ids are forgotten (the state goes with the error, sessions.js keeps it), and learned again at the next read. */
function forget(err, state) {
  if (err.kind !== 'stale') return err;
  delete state.queries;
  err.message += ': LinkedIn changed, Swim learns its queries again next time';
  err.kind = '';
  err.state = state;
  return err;
}

async function read(wc, state, { pause }) {
  const wait = () => pause(GAP);
  state = { known: {}, ...state };
  if (!state.queries) state.queries = await learn(wc, pause);
  await open(wc, BASE + '/robots.txt');   /* a light page of LinkedIn's own, from which to ask */
  const meJson = await api(wc, BASE + '/voyager/api/me');
  const mini = [...index(meJson).values()].find((o) => o.publicIdentifier) || {};
  const id = String(mini.dashEntityUrn || mini.entityUrn || '').split(':').pop();
  if (!id) throw fail('Could not tell who is signed in to LinkedIn', '');
  const me = { urn: `urn:li:fsd_profile:${id}`, name: [mini.firstName, mini.lastName].filter(Boolean).join(' '),
    url: mini.publicIdentifier ? `${BASE}/in/${mini.publicIdentifier}/` : '' };

  const floor = state.filled ? '' : new Date(Date.now() - DAYS * 864e5).toISOString();
  const convs = new Map();
  let before = 0;
  try {
    for (let page = 0; page < PAGES; page++) {
      await wait();
      const url = query(state.queries.conversations, `category:INBOX,count:20,mailboxUrn:${urn(me.urn)}${before ? `,lastUpdatedBefore:${before}` : ''}`);
      const got = conversations(await api(wc, url), me.urn).filter((c) => !convs.has(c.id));
      got.forEach((c) => convs.set(c.id, c));
      const oldest = got.reduce((a, c) => (!a || c.last < a ? c.last : a), '');
      const reached = got.some((c) => state.known[c.id] && state.known[c.id] >= c.last);   /* down to what was read */
      if (!got.length || reached || (floor ? oldest < floor : state.filled)) break;
      before = Date.parse(oldest);
    }
  } catch (err) { throw forget(err, state); }

  const changed = [...convs.values()].filter((c) => (!floor || c.last >= floor) && state.known[c.id] !== c.last)
    .sort((a, b) => (a.last < b.last ? 1 : -1));
  const out = [];
  for (const c of changed.slice(0, MOST)) {
    await wait();
    try {
      out.push(...messages(await api(wc, query(state.queries.messages, `conversationUrn:${urn(c.id)}`)), c.id, me.urn));
    } catch (err) { throw forget(err, state); }
    state.known[c.id] = c.last;
  }
  if (changed.length <= MOST) state.filled = true;
  return { me, conversations: [...convs.values()], messages: out, state };
}

/* One reply, into a conversation, as the messaging page sends it. Who is signed in comes from the last read. */
async function send(wc, state, item, { pause }) {
  await open(wc, BASE + '/robots.txt');
  const meJson = await api(wc, BASE + '/voyager/api/me');
  const mini = [...index(meJson).values()].find((o) => o.publicIdentifier) || {};
  const id = String(mini.dashEntityUrn || mini.entityUrn || '').split(':').pop();
  if (!id) throw fail('Could not tell who is signed in to LinkedIn', '');
  await pause(1500);
  const body = { message: { body: { attributes: [], text: item.text }, renderContentUnions: [], conversationUrn: item.conversation,
    originToken: require('crypto').randomUUID() }, mailboxUrn: `urn:li:fsd_profile:${id}`,
    trackingId: String.fromCharCode(...require('crypto').randomBytes(16)), dedupeByClientGeneratedToken: false };
  const r = await within(wc.executeJavaScript(`(async () => {
    const m = document.cookie.match(/JSESSIONID="?([^";]+)/);
    try {
      const r = await fetch(${JSON.stringify(BASE + '/voyager/api/voyagerMessagingDashMessengerMessages?action=createMessage')}, {
        method: 'POST', credentials: 'include', body: ${JSON.stringify(JSON.stringify(body))},
        headers: { 'csrf-token': m ? m[1] : '', 'content-type': 'text/plain;charset=UTF-8', accept: 'application/json', 'x-restli-protocol-version': '2.0.0' } });
      return { status: r.status, text: r.ok ? '' : (await r.text()).slice(0, 200) };
    } catch (e) { return { status: 0, text: String(e) }; }
  })()`, true), 'sending the reply');
  if (r.status === 401) throw fail('Signed out of LinkedIn', 'signedout');
  if (r.status === 429 || r.status === 999) throw fail(`LinkedIn asked to slow down (${r.status})`, 'pushback');
  if (r.status < 200 || r.status >= 300) throw fail(`LinkedIn refused the reply (${r.status || r.text})`, '');
}

module.exports = { cookie: 'li_at', signedIn, read, send, conversations, messages, urn, query };
