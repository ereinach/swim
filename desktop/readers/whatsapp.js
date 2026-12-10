/* WhatsApp's chats, read from WhatsApp Desktop's own database on this Mac (sessions.js runs it, in Zero only).

   WhatsApp has no API for a person's chats. The Mac app keeps them in a SQLite file of its group container; this
   reads it, read-only, with the Mac's own `sqlite3`: nothing goes to WhatsApp, and WhatsApp cannot tell. macOS asks
   once whether Swim may read another app's data. No sign-in: the app installed and linked is the sign-in (`signedIn`).

   A read: the chats of the last 90 days (for their names and unread counts), and the messages since the last read
   (90 days back the first time), at most `MOST` at once: what is left comes at the next read, two minutes on.
   `send`: a reply the owner confirmed in Swim opens WhatsApp at its chat with the text typed in; the owner presses
   Enter. A group, or a contact WhatsApp knows by no number, has no address to open: the text is put on the clipboard
   and WhatsApp brought forward, to paste in the chat.

   The schema (ChatStorage.sqlite, Core Data's: tables Z<ENTITY>, dates in seconds since 2001-01-01) as seen on
   2026-12-10: ZWACHATSESSION (ZCONTACTJID, ZPARTNERNAME, ZUNREADCOUNT, ZLASTMESSAGEDATE, ZSESSIONTYPE, ZREMOVED,
   ZHIDDEN), ZWAMESSAGE (ZCHATSESSION, ZISFROMME, ZMESSAGEDATE, ZTEXT, ZMESSAGETYPE, ZSTANZAID, ZFROMJID, ZPUSHNAME,
   ZGROUPMEMBER), ZWAGROUPMEMBER and ZWAPROFILEPUSHNAME for who wrote in a group; their columns are asked first
   (`columns`), so a version without one still reads. Errors carry a `kind`, as LinkedIn's reader's do. */
'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFile } = require('child_process');

const DB = process.env.SWIM_WHATSAPP_DB || path.join(os.homedir(), 'Library', 'Group Containers', 'group.net.whatsapp.WhatsApp.shared', 'ChatStorage.sqlite');
const SQLITE = process.platform === 'darwin' ? '/usr/bin/sqlite3' : 'sqlite3';
const DAYS = 90;
const MOST = 5000;              /* messages in one read */
const EPOCH = 978307200;        /* 2001-01-01, where Core Data counts from, in Unix seconds */
const KIND = { 1: 'a photo', 2: 'a video', 3: 'a voice message', 4: 'a contact', 5: 'a location', 8: 'a document', 11: 'a GIF', 15: 'a sticker' };
const QUIET = new Set([6, 10, 14]);   /* group events, call notices, deleted messages: nothing to read */

function fail(message, kind) { const e = new Error(message); e.kind = kind; return e; }

async function signedIn() {
  return process.platform === 'darwin' || !!process.env.SWIM_WHATSAPP_DB ? fs.existsSync(DB) : false;
}

function sql(query) {
  return new Promise((done, no) => {
    execFile(SQLITE, ['-readonly', '-json', DB, query], { maxBuffer: 64 * 1024 * 1024, timeout: 60 * 1000 }, (err, out, errText) => {
      if (!err) { try { return done(out.trim() ? JSON.parse(out) : []); } catch (x) { return no(fail(`WhatsApp: could not read the answer (${x.message})`, '')); } }
      const why = String(errText || err.message);
      if (/authoriz|not permitted|operation not permitted|unable to open/i.test(why)) return no(fail('Swim may not read WhatsApp\'s data: allow it in System Settings → Privacy & Security, then Read now', 'signedout'));
      if (/locked|busy/i.test(why)) return no(fail('WhatsApp was writing its database: read again in a moment', 'offline'));
      no(fail(`WhatsApp: ${why.trim().slice(0, 200)}`, ''));
    });
  });
}

/* The columns a table has, so a query names only those. */
async function columns(table) {
  return new Set((await sql(`PRAGMA table_info(${table});`)).map((c) => c.name));
}

const iso = (s) => new Date((Number(s) + EPOCH) * 1000).toISOString();
const since = (ms) => ms / 1000 - EPOCH;
/* A person's address: the number for a phone's chat, else WhatsApp's own id. */
const number = (jid) => /^\d{6,}@s\.whatsapp\.net$/.test(jid || '') ? '+' + jid.split('@')[0] : '';
const who = (jid, name) => ({ urn: number(jid) || String(jid || ''), name: String(name || '') || number(jid) || '', url: '', headline: '' });
const isGroup = (jid) => /@g\.us$/.test(jid || '');

/* The chats as sessions.py keeps conversations. Rows are ZWACHATSESSION's. */
function conversations(rows) {
  return rows.filter((c) => c.ZCONTACTJID && !/status@broadcast|@newsletter$/.test(c.ZCONTACTJID) && !c.ZREMOVED).map((c) => ({
    id: c.ZCONTACTJID, title: String(c.ZPARTNERNAME || ''), last: c.ZLASTMESSAGEDATE == null ? '' : iso(c.ZLASTMESSAGEDATE),
    unread: Math.max(0, Number(c.ZUNREADCOUNT) || 0), url: number(c.ZCONTACTJID) ? `whatsapp://send?phone=${number(c.ZCONTACTJID).slice(1)}` : '',
    people: isGroup(c.ZCONTACTJID) ? [] : [who(c.ZCONTACTJID, c.ZPARTNERNAME)],
  }));
}

/* The messages as sessions.py keeps them. Rows are ZWAMESSAGE's with their chat's jid and name (`chat`, `partner`),
   and, in a group, the writer's (`member`, `membername`). */
function messages(rows) {
  const out = [];
  for (const m of rows) {
    const type = Number(m.ZMESSAGETYPE) || 0;
    if (QUIET.has(type) || !m.chat) continue;
    const text = String(m.ZTEXT || '').trim() || (KIND[type] ? `[${KIND[type]}]` : '');
    if (!text) continue;
    const me = !!m.ZISFROMME;
    const from = me ? { urn: '', name: '', url: '', headline: '' }
      : isGroup(m.chat) ? who(m.member || m.ZFROMJID, m.membername || m.ZPUSHNAME) : who(m.chat, m.partner || m.ZPUSHNAME);
    out.push({ id: `${m.chat}/${m.ZSTANZAID || m.Z_PK}`, conversation: m.chat, date: iso(m.ZMESSAGEDATE), from, text, me });
  }
  return out;
}

async function read(_wc, state) {
  if (!await signedIn()) throw fail('WhatsApp Desktop is not on this Mac, or has not been opened yet', 'signedout');
  const from = state.since != null ? state.since - 120 : since(Date.now() - DAYS * 864e5);
  const chats = await sql(`SELECT Z_PK, ZCONTACTJID, ZPARTNERNAME, ZUNREADCOUNT, ZLASTMESSAGEDATE, ZREMOVED FROM ZWACHATSESSION
    WHERE ZLASTMESSAGEDATE > ${since(Date.now() - DAYS * 864e5)};`);
  const mc = await columns('ZWAGROUPMEMBER'), pc = await columns('ZWAPROFILEPUSHNAME');
  const member = mc.has('ZMEMBERJID'), names = [mc.has('ZCONTACTNAME') && 'g.ZCONTACTNAME', mc.has('ZFIRSTNAME') && 'g.ZFIRSTNAME',
    member && pc.has('ZJID') && pc.has('ZPUSHNAME') && '(SELECT p.ZPUSHNAME FROM ZWAPROFILEPUSHNAME p WHERE p.ZJID = g.ZMEMBERJID LIMIT 1)'].filter(Boolean);
  const rows = await sql(`SELECT m.Z_PK, m.ZISFROMME, m.ZMESSAGEDATE, m.ZTEXT, m.ZMESSAGETYPE, m.ZSTANZAID, m.ZFROMJID, m.ZPUSHNAME,
      c.ZCONTACTJID AS chat, c.ZPARTNERNAME AS partner${member ? ', g.ZMEMBERJID AS member' : ''}${names.length ? `, COALESCE(${names.join(', ')}) AS membername` : ''}
    FROM ZWAMESSAGE m JOIN ZWACHATSESSION c ON c.Z_PK = m.ZCHATSESSION
    ${member ? 'LEFT JOIN ZWAGROUPMEMBER g ON g.Z_PK = m.ZGROUPMEMBER' : ''}
    WHERE m.ZMESSAGEDATE > ${from} ORDER BY m.ZMESSAGEDATE LIMIT ${MOST};`);
  const last = rows.length ? Number(rows[rows.length - 1].ZMESSAGEDATE) : null;
  return { me: { urn: '', name: 'Me', url: '' }, conversations: conversations(chats), messages: messages(rows),
    state: { since: last != null ? last : state.since != null ? state.since : from } };
}

/* One reply: WhatsApp opened at its chat with the text typed in, for the owner to press Enter. */
async function send(_wc, _state, item) {
  const { shell, clipboard } = require('electron');
  const phone = number(item.conversation);
  if (phone) return shell.openExternal(`whatsapp://send?phone=${phone.slice(1)}&text=${encodeURIComponent(item.text)}`);
  clipboard.writeText(item.text);
  await shell.openExternal('whatsapp://');
}

module.exports = { local: true, every: 2 * 60 * 1000, cookie: '', signedIn, read, send, conversations, messages, number };
