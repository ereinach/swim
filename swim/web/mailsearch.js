'use strict';
/* Mail search beyond what Swim holds (swim/mailsearch.py). The box searches the mail held as the owner types (bodies and
   a few of Gmail's operators, on the server); under its results, "Search all of Gmail" (or Enter in the box) asks the
   mailbox's own search, once, the query as typed, a page at a time. Its rows open on the usual conversation page, an
   old one fetched from the mailbox then. What it found is kept here per workspace, for the query it was asked for:
   a refresh draws it again and asks nothing. */
const MAIL_REMOTE = {};   /* workspace -> { q, rows, more, errors, busy } */
const MAIL_SERVICE_NAME = { gmail: 'Gmail', outlook: 'Outlook' };
/* What the button names: one mailbox by its service, several by their count. */
function mailRemoteNames(boxes) {
  if (!boxes || !boxes.length) return '';
  if (boxes.length === 1) return MAIL_SERVICE_NAME[boxes[0].app] || boxes[0].label;
  const apps = [...new Set(boxes.map((b) => b.app))];
  return apps.length === 1 ? `your ${boxes.length} ${MAIL_SERVICE_NAME[apps[0]] || apps[0]} mailboxes` : `your ${boxes.length} mailboxes`;
}
/* The rows not shown already: each conversation once, none the local results hold. */
function mailRemoteFresh(rows, shown) {
  const seen = new Set(shown);
  return (rows || []).filter((r) => !seen.has(r.key) && seen.add(r.key));
}
/* A page more added to what was found: newest first, each conversation once. */
function mailRemoteMerge(was, got) {
  const by = new Map((was || []).map((r) => [r.key, r]));
  for (const r of got || []) if (!by.has(r.key)) by.set(r.key, r);
  return [...by.values()].sort((a, b) => (b.date > a.date ? 1 : -1));
}
/* Under the local results (inbox.js): what the local search could not do, then the mailbox's search, asked or not. */
function mailRemoteRows(wid, q, mailbox, convs, view) {
  if (!q || view === 'threads' || view === 'history') return '';
  const s = (mailbox || {}).search || {}, boxes = s.mailboxes || [], names = mailRemoteNames(boxes);
  const notes = [];
  if ((s.unsupported || []).length) notes.push(`${s.unsupported.join(' ')} works in ${names || "the mailbox's own search"} only.`);
  if (s.partial) notes.push(`Bodies searched back to ${s.partial}.`);
  let out = notes.length ? `<div class="msnote mu cond">${esc(notes.join(' '))}</div>` : '';
  if (!boxes.length) return out;
  const r = MAIL_REMOTE[wid];
  if (!r || r.q !== q) {
    return out + `<button class="row msall" id="msall" title="${esc(boxes.map((b) => b.label).join(', '))}: every message, operators included">
      <span class="text"><span class="title">Search all of ${esc(names)}</span><span class="preview">“${esc(q)}”, beyond the 90 days Swim keeps</span></span><span class="cond mu">Enter</span></button>`;
  }
  const rows = mailRemoteFresh(r.rows, (convs || []).map((c) => c.key));
  const body = rows.length ? rows.map((c) => mailRowButton({ ...c, focus: c.held ? '' : `From ${MAIL_SERVICE_NAME[c.app] || c.mailbox}` })).join('')
    : r.busy ? '' : '<div class="msnote mu">Nothing more there.</div>';
  const errs = (r.errors || []).map((e) => `<div class="msnote mu">${esc(e.mailbox)}: ${esc(e.error)}</div>`).join('');
  const more = r.busy ? `<div class="msnote mu" role="status">Searching ${esc(names)}…</div>`
    : Object.keys(r.more || {}).length ? '<button class="more mu" id="msmore">Show more from the mailbox</button>' : '';
  return out + `<div class="section msfound"><div class="label">In ${esc(names)}</div>${body}${errs}${more}</div>`;
}
/* Ask the mailbox (Enter, the button): once per query; `more`, its next page. */
async function mailRemoteAsk(wid, q, more = null) {
  if (!q) return;
  const was = MAIL_REMOTE[wid];
  if (!more && was && was.q === q) return;
  if (was && was.busy) return;
  MAIL_REMOTE[wid] = { q, rows: more && was ? was.rows : [], more: {}, errors: [], busy: true };
  inbox(false).catch(() => {});
  let got;
  try { got = await api(`/ws/${wid}/mail/search`, 'POST', { q, ...(more ? { more } : {}) }); } catch (e) { got = { rows: [], more: {}, errors: [{ mailbox: 'Search', error: e.message }] }; }
  const now = MAIL_REMOTE[wid];
  if (!now || now.q !== q) return;   /* the owner searched something else meanwhile */
  MAIL_REMOTE[wid] = { q, rows: mailRemoteMerge(now.rows, got.rows), more: got.more || {}, errors: got.errors || [], busy: false };
  if (S.route.page === 'inbox' && S.route.wid === wid) inbox(false).catch(() => {});
}
function mailRemoteWire(wid) {
  const q = MAIL_Q[wid];
  if ($('#msall')) $('#msall').onclick = () => mailRemoteAsk(wid, q);
  if ($('#msmore')) $('#msmore').onclick = () => mailRemoteAsk(wid, q, (MAIL_REMOTE[wid] || {}).more);
}
/* On the conversation page: one Swim does not keep, fetched from the mailbox for the owner (mail.js). */
function mailFoundChip(c) {
  return c.found ? `<span class="mailhchip" title="Older than the mail Swim keeps: fetched from the mailbox to read here">From ${esc(MAIL_SERVICE_NAME[c.app] || 'the mailbox')}</span>` : '';
}
