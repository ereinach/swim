/* Instagram's direct messages, read through the owner's sign-in (sessions.js runs it, in a hidden window on the profile).

   Instagram has no API for a person's inbox: this asks what instagram.com's own Messages page asks, from a page of its
   own, with its cookies, and only reads. The page asks through one address, /api/graphql, a named query each time
   (`DOCS`); the REST addresses it used before (/api/v1/direct_v2/) answer 404 on the web since December 2026. A query
   is sent by its number (`doc_id`), which Instagram changes when it deploys: the numbers known are tried first, and when
   one is refused the Messages page is opened and its own scripts are read for the new one (`discover`), kept in the
   state. Instagram's chats are not end-to-end encrypted since May 2026, so what the page is sent is the text itself.

   A read: who the owner is and the conversations of the inbox's first page, newest first, then the messages of each
   conversation that changed (90 days back the first time). And `send`: one reply the owner confirmed in Swim, posted as
   instagram.com posts it. A pause between two requests, a cap per read: what is left waits for the next one. Errors
   carry a `kind`: `offline`, `signedout`, `pushback` (a limit, a security check: sessions.js waits longer) or none.
   Message requests (people the owner does not follow) are not read. Built to the shapes other readers of the same page
   found (github.com/sleepycroc/termsg/pull/83, mautrix-meta). */
'use strict';

const BASE = 'https://www.instagram.com';
const APP = '936619743392459';   /* the id instagram.com's own page sends, when the page does not say another */
const DAYS = 90;
const MOST = 30;     /* conversations whose messages are read in one read */
const BACK = 3;      /* more pages of a conversation's messages, the first time, to reach DAYS */
const GAP = 2500;    /* between two requests, doubled at most at random */
const SCRIPTS = 150; /* scripts of the Messages page read at most when looking for a query's number */

/* The queries, by the name the page gives each, with the number it was sent by on 2026-12-18. */
const DOCS = {
  PolarisDirectInboxQuery: '27262915580045003',
  IGDThreadDetailQuery: '37117700834487428',
  IGDMessageListOffMsysQuery: '27502152406082940',
  IGDirectTextSendMutation: '26911679871773184',
};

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

/* One request from the page, as its own scripts make it: a GET, or a POST of a form. */
async function fetchIn(wc, url, form, headers = {}) {
  const r = await within(wc.executeJavaScript(`(async () => {
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    const form = ${JSON.stringify(form || null)};
    try {
      const r = await fetch(${JSON.stringify(url)}, { method: form ? 'POST' : 'GET', credentials: 'include',
        body: form ? new URLSearchParams(form).toString() : undefined,
        headers: { 'X-CSRFToken': m ? m[1] : '', ...${JSON.stringify(headers)},
          ...(form ? { 'Content-Type': 'application/x-www-form-urlencoded' } : {}) } });
      return { status: r.status, url: r.url, text: await r.text() };
    } catch (e) { return { status: 0, url: '', text: '', error: String(e) }; }
  })()`, true), 'a request');
  const bad = trouble(r);
  if (bad) throw bad;
  return r.text;
}

async function open(wc, url) {
  await within(wc.loadURL(url).catch(() => { /* a redirect aborts the first load */ }), `loading ${url}`);
  const now = wc.getURL();
  if (/\/accounts\/login/.test(now)) throw fail('Signed out of Instagram', 'signedout');
  if (/\/challenge\//.test(now)) throw fail('Instagram asked to check it is you: open Instagram in the browser and sign in again', 'pushback');
}

/* ------------------------------------------------------------------ the page's settings (pure) */

/* The object written after `"<name>",[],` in a page (its settings are `["Name",[],{…},id]`), read to its closing brace. */
function entry(html, name) {
  const at = html.indexOf(`"${name}",[],{`);
  if (at < 0) return null;
  let i = html.indexOf('{', at), depth = 0, quoted = false;
  const from = i;
  for (; i < html.length; i++) {
    const c = html[i];
    if (quoted) { if (c === '\\') i++; else if (c === '"') quoted = false; continue; }
    if (c === '"') quoted = true;
    else if (c === '{') depth++;
    else if (c === '}' && --depth === 0) break;
  }
  try { return JSON.parse(html.slice(from, i + 1)); } catch { return null; }
}

/* What a request needs from the Messages page's HTML: its tokens, its app id, who is signed in, its scripts. */
function settings(html) {
  const dtsg = (entry(html, 'DTSGInitData') || {}).token || '';
  const lsd = (entry(html, 'LSD') || {}).token || '';
  const user = entry(html, 'CurrentUserInitialData') || {};
  const viewer = (entry(html, 'PolarisViewer') || {}).data || null;   /* none on some pages: not a sign-out */
  const device = (entry(html, 'IGDMqttWebDeviceID') || {}).clientId || '';
  const scripts = [...new Set([...html.matchAll(/<script[^>]+src="(https:\/\/[^"]+\.js[^"]*)"/g)].map((m) => m[1].replace(/&amp;/g, '&')))];
  return { dtsg, lsd, app: String(user.APP_ID || APP), viewer, eimu: String(user.IG_USER_EIMU || ''), device, scripts };
}

/* A query's number, as a script of the page declares it, or ''. */
function docIn(js, name) {
  const esc = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const m = js.match(new RegExp(`__d\\("${esc}_instagramRelayOperation",\\[\\],\\(function\\([^)]*\\)\\{e\\.exports="(\\d+)"`))
    || js.match(new RegExp(`id:"(\\d+)",metadata:\\{\\},name:"${esc}"`))
    || js.match(new RegExp(`"${esc}_instagramRelayOperation"[^"]{0,80}"(\\d{10,})"`));
  return m ? m[1] : '';
}

/* What a /api/graphql answer says: its data, or an error with its kind. Pure. */
function answer(text) {
  let json;
  try { json = JSON.parse(String(text || '').replace(/^for \(;;\);/, '')); } catch { throw fail('Instagram answered something that is not JSON', ''); }
  const codes = [json.error, ...(json.errors || []).map((e) => e && e.code)].filter(Boolean).map(Number);
  const said = json.errorSummary || json.errorDescription || ((json.errors || [])[0] || {}).message || '';
  /* "Please log in" to a query, though the Messages page just opened signed in (page()): the request lacks what the
     page sends (its account in `av`), never a sign-out: a real one sends the page to the login first. */
  if (codes.includes(1357001)) throw fail(`Instagram refused the query as not signed in (1357001)${said ? ': ' + String(said).slice(0, 120) : ''}`, '');
  if (codes.includes(1675004)) throw fail('Instagram asked to slow down', 'pushback');
  if (codes.includes(1357004)) throw fail('Instagram asked to reload the page', 'stale');
  if (!json.data || codes.length) throw fail(`Instagram refused the query${said ? ': ' + String(said).slice(0, 120) : ''}`, 'refused');
  return json.data;
}

/* ------------------------------------------------------------------ reading Instagram's answers (pure) */

const iso = (ms) => { const n = Number(ms); return n ? new Date(Math.floor(n > 1e14 ? n / 1000 : n)).toISOString() : ''; };
const id = (v) => (v === undefined || v === null ? '' : String(v));

function person(u) {
  if (!u) return null;
  const at = u.username || '';
  return { urn: id(u.id || u.pk_id || u.pk), name: u.full_name || at, url: at ? `${BASE}/${at}/` : '', headline: at ? '@' + at : '' };
}

/* The threads of an inbox answer, pinned ones once. */
function threadsOf(data) {
  const box = (data && data.get_slide_mailbox_for_iris_subscription) || {};
  const all = [...((box.threads_by_folder || {}).edges || []).map((e) => e && e.node), ...(box.pinned_threads_v2 || [])]
    .map((n) => (n && (n.as_ig_direct_thread || n)) || null).filter((t) => t && t.id);
  const once = new Map();
  for (const t of all) if (!once.has(id(t.id))) once.set(id(t.id), t);   /* the folder's copy, whole, before the pinned one */
  return [...once.values()];
}

/* The owner, from the page's settings and the inbox: the account's id, name and the id their messages are sent with. */
function viewer(data, page = {}, account = '') {
  const t = threadsOf(data).find((x) => x.viewer) || {};
  const v = t.viewer || {}, name = (page.viewer || {}).username || v.username || '';
  const sends = id(v.interop_messaging_user_fbid) !== '0' && v.interop_messaging_user_fbid ? id(v.interop_messaging_user_fbid) : page.eimu || '';
  return { urn: id(account || v.id), name: v.full_name || name, url: name ? `${BASE}/${name}/` : '', headline: name ? '@' + name : '', sends };
}

/* The conversations of an inbox answer, the owner left out of their people. */
function conversations(data, me) {
  return threadsOf(data).map((t) => {
    const people = (t.users || []).map(person).filter((p) => p && p.urn && p.urn !== me.urn);
    const last = Number(t.last_activity_timestamp_ms) || 0;
    const mine = (t.slide_read_receipts || []).find((r) => me.sends && id(r.participant_fbid) === me.sends);
    const unread = t.marked_as_unread === true || (!!mine && Number(mine.watermark_timestamp_ms) < last);
    return { id: id(t.id), url: `${BASE}/direct/t/${id(t.id)}/`, title: t.thread_title && t.is_group ? t.thread_title : '',
      last: iso(last), unread: unread ? 1 : 0, people, users: t.users || [] };
  }).filter((c) => c.id && c.last);
}

/* The text of one message: its words, else what it is ("[image]", "[shared post]"). */
function textOf(n) {
  const c = n.content || {}, kind = String(c.__typename || '');
  if (n.text_body || c.text_body) return String(n.text_body || c.text_body);
  if (kind === 'SlideMessageXMAContent') return String(c.xma_text_body || (c.xma || {}).title_text || (c.xma || {}).target_url || '[shared post]');
  if (kind === 'SlideMessageAdminText') return (c.text_fragments || []).map((f) => f.plaintext || '').join('');
  const what = kind.replace(/^SlideMessage|Content$/g, '').replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase();
  return what ? `[${what}]` : String(n.igd_snippet || '');
}

/* A thread's messages (`slide_messages`, newest first), oldest first, from whom, the owner's own marked. */
function messages(thread, conversation, me, users = []) {
  const by = new Map();
  for (const u of [...users, ...((thread && thread.users) || [])]) {
    const p = person(u);
    if (p && u.interop_messaging_user_fbid && id(u.interop_messaging_user_fbid) !== '0') by.set(id(u.interop_messaging_user_fbid), p);
    if (p) by.set(p.urn, p);
  }
  return (((thread && thread.slide_messages) || {}).edges || []).map((e) => e && e.node).filter(Boolean).map((n) => {
    const from = id(n.sender_fbid), mine = !!me.sends && from === me.sends;
    return { id: id(n.message_id || n.id), conversation, date: iso(n.timestamp_ms),
      from: mine ? { urn: me.urn, name: '', url: '' } : by.get(from) || { urn: from, name: '', url: '' }, text: textOf(n), me: mine };
  }).filter((m) => m.id && m.date && m.text).reverse();
}

/* ------------------------------------------------------------------ asking */

/* The page's settings, read from the Messages page itself, opened in the window as the owner opens it: its own module
   registry when it has one (`require`), else the settings written in its inline scripts. Signed in or not is the
   cookie's to say (`sessionid`, and a page that sends to the login), never a setting the page may stop writing. */
async function page(wc) {
  if (!await signedIn(wc.session)) throw fail('Signed out of Instagram', 'signedout');
  await open(wc, BASE + '/direct/inbox/');
  let got = {};
  for (let tries = 0; tries < 3 && !(got.dtsg && got.lsd); tries++) {
    if (tries) await new Promise((ok) => setTimeout(ok, 2000));
    got = await within(wc.executeJavaScript(`(() => {
      const entry = ${entry.toString()};
      const settings = ${settings.toString()};
      const APP = ${JSON.stringify(APP)};
      const html = [...document.scripts].filter((x) => !x.src).map((x) => x.textContent).join('\\n');
      const got = settings(html);
      const mod = (n) => { try { return typeof window.require === 'function' ? window.require(n) : null; } catch { return null; } };
      got.dtsg = got.dtsg || (mod('DTSGInitialData') || mod('DTSGInitData') || {}).token || '';
      got.lsd = got.lsd || (mod('LSD') || {}).token || '';
      const user = mod('CurrentUserInitialData') || {};
      if (user.APP_ID && got.app === APP) got.app = String(user.APP_ID);
      got.eimu = got.eimu || String(user.IG_USER_EIMU || '');
      got.viewer = got.viewer || (mod('PolarisViewer') || {}).data || null;
      got.device = got.device || (mod('IGDMqttWebDeviceID') || {}).clientId || '';
      got.scripts = [];
      return got;
    })()`, true), 'reading the Messages page');
  }
  if (!got.dtsg || !got.lsd) {
    const missing = [!got.dtsg && 'fb_dtsg', !got.lsd && 'lsd'].filter(Boolean).join(', ');
    throw fail(`Instagram's Messages page did not give what a request needs (${missing})`, '');
  }
  return got;
}

/* The numbers of the queries, read from the scripts the Messages page loads (opened for it, then left). */
async function discover(wc, names) {
  await open(wc, BASE + '/direct/inbox/');
  await new Promise((ok) => setTimeout(ok, 5000));
  return within(wc.executeJavaScript(`(async () => {
    const names = ${JSON.stringify(names)}, found = {};
    const urls = [...new Set([...document.scripts].map((s) => s.src).concat(performance.getEntriesByType('resource').map((r) => r.name))
      .filter((u) => /\\.js(\\?|$)/.test(u)))].slice(0, ${SCRIPTS});
    const docIn = ${docIn.toString()};
    for (const u of urls) {
      let js = '';
      try { js = await (await fetch(u)).text(); } catch { continue; }
      for (const n of names) if (!found[n]) { const d = docIn(js, n); if (d) found[n] = d; }
      if (names.every((n) => found[n])) break;
    }
    return found;
  })()`, true), 'reading the page\'s scripts', 3 * LIMIT);
}

/* A query's form, as the Messages page posts it: the account in `av` (its IG_USER_EIMU, else the ds_user_id cookie),
   `__user` 0 (the Facebook user, none on Instagram: an Instagram id there is a mismatch, answered "please log in"),
   `jazoest` worked out from fb_dtsg as the page does. Pure. */
function form(ctx, name, variables) {
  const dtsg = ctx.page.dtsg || '';
  return {
    av: ctx.page.eimu || ctx.me.urn || '', __user: '0', __a: '1', __d: 'www', __comet_req: '7',
    fb_dtsg: dtsg, jazoest: '2' + [...dtsg].reduce((n, c) => n + c.charCodeAt(0), 0), lsd: ctx.page.lsd,
    fb_api_caller_class: 'RelayModern', fb_api_req_friendly_name: name, variables: JSON.stringify(variables),
    server_timestamps: 'true', doc_id: (ctx.state.docs || {})[name] || DOCS[name],
  };
}

/* One query, by its name: with the number kept, else known; refused, the page's own number is looked for once. */
async function gql(wc, ctx, name, variables) {
  const ask = () => fetchIn(wc, BASE + '/api/graphql', form(ctx, name, variables), { 'X-IG-App-ID': ctx.page.app, 'X-FB-LSD': ctx.page.lsd, 'X-FB-Friendly-Name': name, 'X-ASBD-ID': '129477' }).then(answer);
  try { return await ask(); } catch (err) {
    if (err.kind === 'stale') { ctx.page = await page(wc); return ask(); }
    if (err.kind !== 'refused' || ctx.looked) throw err;
    ctx.looked = true;
    const found = await discover(wc, Object.keys(DOCS)).catch(() => ({}));
    const fresh = Object.entries(found).filter(([n, d]) => d && d !== ((ctx.state.docs || {})[n] || DOCS[n]));
    if (!fresh.length) throw fail(`${err.message} (${name}): Instagram may have changed its Messages page`, '');
    ctx.state.docs = { ...(ctx.state.docs || {}), ...Object.fromEntries(fresh) };
    ctx.page = await page(wc);
    return ask();
  }
}

/* ------------------------------------------------------------------ a read */

async function read(wc, state, { pause }) {
  const wait = () => pause(GAP);
  state = { known: {}, docs: {}, ...state };
  const account = ((await wc.session.cookies.get({ url: BASE, name: 'ds_user_id' }))[0] || {}).value || '';
  const ctx = { state, page: await page(wc), me: { urn: account } };
  try {
    const inbox = await gql(wc, ctx, 'PolarisDirectInboxQuery', {
      device_id_for_iris_subscription: ctx.page.device || require('crypto').randomUUID(),
      __relay_internal__pv__IGDIsProfessionalAccountGKrelayprovider: false,
      __relay_internal__pv__IGDPinnedThreadsRenderEnabledGKrelayprovider: true,
      __relay_internal__pv__IGDMaxUnreadMessagesCountrelayprovider: 5,
      __relay_internal__pv__PolarisAIGMAccountLabelEnabledrelayprovider: false,
      __relay_internal__pv__IGDThreadListActionsEnabledGKrelayprovider: true,
    });
    const me = viewer(inbox, ctx.page, account);
    if (!me.urn) throw fail('Could not tell who is signed in to Instagram', '');
    ctx.me = me;
    const floor = state.filled ? '' : new Date(Date.now() - DAYS * 864e5).toISOString();
    const convs = conversations(inbox, me);
    const changed = convs.filter((c) => (!floor || c.last >= floor) && state.known[c.id] !== c.last).sort((a, b) => (a.last < b.last ? 1 : -1));
    const out = [];
    for (const c of changed.slice(0, MOST)) {
      await wait();
      const data = await gql(wc, ctx, 'IGDThreadDetailQuery', {
        thread_fbid: c.id, min_uq_seq_id: null,
        __relay_internal__pv__IGDEnableOffMsysChatThemesQErelayprovider: false,
        __relay_internal__pv__IGDInitialMessagePageCountrelayprovider: 20,
        __relay_internal__pv__PolarisAIGMAccountLabelEnabledrelayprovider: false,
      });
      let thread = (data.get_slide_thread_nullable || {}).as_ig_direct_thread || {};
      const got = messages(thread, c.id, me, c.users);
      for (let more = 0; floor && more < BACK; more++) {   /* the first time, back to DAYS */
        const info = (thread.slide_messages || {}).page_info || {};
        if (!info.has_next_page || !info.end_cursor || !got.length || got[0].date < floor) break;
        await wait();
        const older = await gql(wc, ctx, 'IGDMessageListOffMsysQuery', {
          id: c.id, first: 20, after: info.end_cursor, before: null, last: null, older_than_message_id: null, newer_than_message_id: null,
          __relay_internal__pv__IGDInitialMessagePageCountrelayprovider: 20,
        });
        thread = (older.fetch__SlideThread || {}).as_ig_direct_thread || {};
        got.unshift(...messages(thread, c.id, me, c.users));
      }
      out.push(...got.filter((m) => !floor || m.date >= floor));
      state.known[c.id] = c.last;
    }
    if (changed.length <= MOST) state.filled = true;
    const { sends, ...who } = me;
    return { me: who, conversations: convs.map(({ users, ...c }) => c), messages: out, state };
  } catch (err) { err.state = state; throw err; }   /* a query's number found is kept, whatever came after */
}

/* An offline threading id, as Meta's pages make them: the time in milliseconds, then 22 bits at random. */
function otid() {
  return String((BigInt(Date.now()) << 22n) + BigInt(Math.floor(Math.random() * 4194304)));
}

/* One reply, into a conversation, as the direct page sends it. */
async function send(wc, state, item, { pause }) {
  state = { docs: {}, ...state };
  const account = ((await wc.session.cookies.get({ url: BASE, name: 'ds_user_id' }))[0] || {}).value || '';
  const ctx = { state, page: await page(wc), me: { urn: account }, looked: true };   /* never a search for numbers in a send */
  await pause(1500);
  await gql(wc, ctx, 'IGDirectTextSendMutation', {
    ig_thread_igid: item.conversation, recipient_igids: null, offline_threading_id: otid(),
    text: { sensitive_string_value: item.text }, send_attribution: 'igd_web_chat_tab:in_thread',
    reply_to_message_id: null, replied_to_client_context: null, replied_to_item_id: null, mentions: null,
    mentioned_user_ids: null, commands: null, sampled: null, forwarded_from_thread_id: null, is_forwarded_from_own_message: null,
  });
}

module.exports = { cookie: 'sessionid', signedIn, read, send, conversations, messages, viewer, trouble, iso, settings, entry, docIn, answer, form, textOf, otid, discover, DOCS };
