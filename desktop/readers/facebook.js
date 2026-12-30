/* Facebook: the owner's sign-in on facebook.com, shared from Zero to the workspaces that tick it (sessions.js copies its
   cookies), and the reader of Messenger's 1:1 chats (research/connectivity/messenger.md).

   Messenger has no API for a person's inbox, and its 1:1 chats are end-to-end encrypted: what the page fetches is
   ciphertext, decrypted in the page with the keys the owner's PIN restored. So this reads the page as drawn, never an
   internal API: the chat list at facebook.com/messages, then each chat that changed, opened at its address, its messages
   read from the line the page writes for each ("Message sent Tuesday 8:06pm by Ada: …"). Read-only, paced like one person.

   A chat with a message the owner has not read is never opened: opening it would tell the other person "Seen". Its
   last message is taken from the list's preview, and the whole chat once the owner has read it on their own.
   Group chats are left out for now (1:1 first, the owner's choice).

   And `send`: a reply the owner confirmed in Swim is not sent by Swim. The chat opens in the owner's browser and the text
   is put on the clipboard: they paste it and press Enter. Errors carry a `kind`: `offline`, `signedout`, `pushback`, or
   none (the PIN not entered, said in Preferences). */
'use strict';

const BASE = 'https://www.facebook.com';
const DAYS = 90;
const MOST = 15;            /* chats opened in one read; the rest wait for the next */
const GAP = 4000;           /* between two chats, doubled at most at random */
const SETTLE = 5000;        /* for a page to draw its messages */
const LIMIT = 60 * 1000;

function fail(message, kind) { const e = new Error(message); e.kind = kind; return e; }
function within(promise, what, ms = LIMIT) {
  let timer;
  return Promise.race([promise, new Promise((_, no) => { timer = setTimeout(() => no(fail(`Messenger: ${what} took too long`, '')), ms); })])
    .finally(() => clearTimeout(timer));
}

async function signedIn(ses) {
  return (await ses.cookies.get({ url: BASE, name: 'c_user' })).length > 0;
}

/* ------------------------------------------------------------------ what the page says, read with no page */

const ENCRYPTED = /secured with end-to-end encryption/i;
const PIN = /Enter your PIN to restore/i;
const UNITS = { m: 60e3, h: 3600e3, d: 86400e3, w: 7 * 86400e3, y: 365 * 86400e3 };

/* "7m", "3h", "1d", "2w": how long ago, as a day and time. */
function ago(age, now = Date.now()) {
  const m = String(age || '').trim().match(/^(\d+)\s*([mhdwy])$/i);
  if (!m) return /^(just now|now)$/i.test(String(age || '').trim()) ? new Date(now).toISOString() : '';
  return new Date(now - Number(m[1]) * UNITS[m[2].toLowerCase()]).toISOString();
}

const DAYNAMES = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'];
const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
/* "Tuesday 8:06pm", "Tue 8:06 PM", "Today 3:02pm", "Yesterday at 9am", "Dec 12 4:00pm", "December 12, 2025, 4:00 PM":
   a day and time in the computer's zone, or '' when it reads as none of these. */
function when(text, now = Date.now()) {
  const s = String(text || '').toLowerCase().replace(/\s+at\s+/, ' ').trim();
  const t = s.match(/(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?/) || s.match(/(\d{1,2}):(\d{2})(?!\s*[ap])/);
  let hour = 0, minute = 0;
  if (t) {
    hour = Number(t[1]) % (t[3] ? 12 : 24) + (t[3] === 'p' ? 12 : 0);
    minute = Number(t[2] || 0);
  }
  const base = new Date(now), day = new Date(base.getFullYear(), base.getMonth(), base.getDate());
  const at = (d) => { d.setHours(hour, minute, 0, 0); return d.toISOString(); };
  if (/^today\b/.test(s) || (t && t.index === 0)) return at(day);
  if (/^yesterday\b/.test(s)) { day.setDate(day.getDate() - 1); return at(day); }
  const wd = DAYNAMES.findIndex((n) => s.startsWith(n) || s.startsWith(n.slice(0, 3) + ' '));
  if (wd >= 0) {
    const back = (day.getDay() - wd + 7) % 7 || (t && at(new Date(day)) > base.toISOString() ? 7 : 0);
    day.setDate(day.getDate() - back);
    return at(day);
  }
  const md = s.match(/^([a-z]{3})[a-z]*\.? (\d{1,2})(?:,? (\d{4}))?/) || s.match(/^(\d{1,2}) ([a-z]{3})[a-z]*\.?(?:,? (\d{4}))?/);
  if (md) {
    const [mon, dd] = /^\d/.test(md[1]) ? [md[2], md[1]] : [md[1], md[2]];
    const month = MONTHS.indexOf(mon);
    if (month < 0) return '';
    let year = md[3] ? Number(md[3]) : base.getFullYear();
    const d = new Date(year, month, Number(dd));
    if (!md[3] && d > base) d.setFullYear(--year);
    return at(d);
  }
  return '';
}

/* One row of the chat list, as its lines read: ["Active now", "Ada Sample", "Unread message:", "Hello", "·", "7m"]. */
function row(href, lines, now = Date.now()) {
  const id = (String(href || '').match(/\/messages\/(?:e2ee\/)?t\/([^/?#]+)/) || [])[1];
  const ls = (lines || []).map((l) => String(l).trim()).filter((l) => l && !/^active now$/i.test(l));
  if (!id || !ls.length) return null;
  let i = 0;
  const group = /^group chat:/i.test(ls[0]);
  const title = ls[i++].replace(/^group chat:\s*/i, '');
  if (group && ls[i] === title) i++;   /* a group's name is said twice */
  const unread = /^unread message:?$/i.test(ls[i] || '');
  if (unread) i++;
  const dot = ls.indexOf('·', i);
  const preview = ls.slice(i, dot < 0 ? ls.length : dot).join(' ').trim();
  const age = dot < 0 ? '' : ls[dot + 1] || '';
  return { id, url: `${BASE}/messages/t/${id}`, title, group: group || title.includes(', '), unread, preview,
    locked: ENCRYPTED.test(preview), last: ago(age, now) };
}

/* A short, stable id for a message the page gives none for. */
function hash(s) {
  let h = 5381;
  for (const c of String(s)) h = ((h << 5) + h + c.codePointAt(0)) >>> 0;
  return h.toString(36);
}
const mid = (conv, from, text, n) => `fb:${conv}:${hash(`${from}\n${text}\n${n}`)}`;

/* What the preview of a 1:1 chat says, as its last message: "You: …" is the owner's, the rest the other person's. */
function preview(c) {
  if (!c || c.group || c.locked || !c.preview) return [];
  const mine = /^you(?::| sent| replied| reacted)/i.test(c.preview);
  const text = c.preview.replace(/^you:\s*/i, '');
  const name = mine ? 'You' : c.title;
  return [{ id: mid(c.id, name, text, 0), conversation: c.id, date: c.last, from: person(name, c), text, me: mine }];
}

function person(name, c) {
  return { urn: name === 'You' ? '' : `fb:${c.id}`, name, url: name === 'You' ? '' : c.url };
}

const LINE = /^(?:enter,\s*)?message sent (.+?) by (.+?): ([\s\S]*)$/i;
/* The messages of an open chat, from the lines the page writes for each, oldest first. The same text from the same
   person twice is counted apart, from the newest (`n` 0), so a preview read before and the chat read now name the same message. */
function messages(lines, c, now = Date.now()) {
  const found = [], seen = new Set();
  for (const l of lines || []) {
    const m = String(l).trim().match(LINE);
    if (!m || seen.has(l)) continue;
    seen.add(l);
    found.push({ name: /^you$/i.test(m[2]) ? 'You' : m[2], text: m[3].trim(), at: m[1] });
  }
  const count = new Map();
  return found.reverse().map((f) => {
    const key = `${f.name}\n${f.text}`, n = count.get(key) || 0;
    count.set(key, n + 1);
    return { id: mid(c.id, f.name, f.text, n), conversation: c.id, date: when(f.at, now) || c.last, from: person(f.name, c), text: f.text, me: f.name === 'You' };
  }).reverse();
}

function conversation(c) {
  return { id: c.id, url: c.url, title: '', last: c.last, unread: c.unread ? 1 : 0, people: [{ urn: `fb:${c.id}`, name: c.title, url: c.url }], category: '' };
}

/* ------------------------------------------------------------------ the page */

async function open(wc, url) {
  await within(wc.loadURL(url).catch(() => { /* a redirect aborts the first load */ }), `loading ${url}`);
  const now = wc.getURL();
  if (/\/(login|checkpoint)/.test(now)) throw fail(/checkpoint/.test(now) ? 'Facebook asked to check it is you: open Facebook in the browser' : 'Signed out of Facebook', /checkpoint/.test(now) ? 'pushback' : 'signedout');
}

/* What the page shows now: the list's rows (each link to a chat with its lines), the lines of the body, and whether it asks for the PIN. */
async function look(wc) {
  return within(wc.executeJavaScript(`(() => {
    const rows = [...document.querySelectorAll('a[href*="/messages/t/"], a[href*="/messages/e2ee/t/"]')]
      .map((a) => ({ href: a.getAttribute('href'), lines: (a.innerText || '').split('\\n') }));
    const labels = [...document.querySelectorAll('[aria-label]')].map((e) => e.getAttribute('aria-label'));
    const text = document.body ? document.body.innerText : '';
    return { rows, lines: [...text.split('\\n'), ...labels], pin: /Enter your PIN to restore/i.test(text) };
  })()`, true), 'reading the page');
}

const settle = (pause) => pause(SETTLE / 2);

async function read(wc, state, { pause }) {
  const now = Date.now(), since = new Date(now - DAYS * 86400e3).toISOString();
  const seen = { ...(state.seen || {}) };
  await open(wc, `${BASE}/messages`);
  await settle(pause);
  const page = await look(wc);
  const rows = [...new Map(page.rows.map((r) => row(r.href, r.lines, now)).filter(Boolean).map((c) => [c.id, c])).values()];
  if (!rows.length) throw fail(page.pin ? 'Messenger needs your PIN: open facebook.com/messages in Zero\'s browser and enter it' : 'Messenger: no chat found on the page', '');
  const ones = rows.filter((c) => !c.group && (!c.last || c.last >= since));
  if (ones.length && ones.every((c) => c.locked)) throw fail('Messenger needs your PIN: open facebook.com/messages in Zero\'s browser and enter it', '');
  const out = [];
  let opened = 0;
  for (const c of ones) {
    const mark = `${c.preview}·${c.unread}`;
    if (c.unread) { out.push(...preview(c)); continue; }   /* never opened: that would say "Seen" */
    if (seen[c.id] === mark || c.locked) continue;
    if (opened >= MOST) break;
    opened++;
    await pause(GAP);
    await open(wc, c.url);
    await settle(pause);
    const chat = await look(wc);
    const got = messages(chat.lines, c, now).filter((m) => m.date >= since);
    out.push(...(got.length ? got : preview(c)));
    seen[c.id] = mark;
  }
  return { me: {}, conversations: ones.map(conversation), messages: out, state: { ...state, seen } };
}

/* A reply the owner confirmed: the chat opens in their own browser, the text on the clipboard; they paste and send. */
async function send(_wc, _state, item) {
  const { clipboard, shell } = require('electron');
  const id = String(item.conversation || '').replace(/^.*\/t\//, '');
  if (!/^[\w.-]+$/.test(id)) throw new Error('Messenger: which chat to answer is not known');
  clipboard.writeText(String(item.text || ''));
  await shell.openExternal(`${BASE}/messages/t/${id}`);
}

module.exports = { cookie: 'c_user', signedIn, read, send, row, messages, preview, when, ago };
