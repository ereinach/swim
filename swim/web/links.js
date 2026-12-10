'use strict';
/* Links (swim/links.py, docs/LINKS.md): what a thing links to ("Linked to") and what links to it ("Mentioned in"),
   one hop, asked of `GET /api/ws/<id>/links?of=<address>`. One component for every page that shows a thing: the
   Backlog's task, a person, the books' invoice, payment and filing. A click opens what a line names: a passage in the
   source sheet (sources.js), a record or a person on its page, a web page in the browser. */
const LK_OUT = { source: 'came from', about: 'about', mentions: 'mentions', related: 'related', with: 'with', 'part-of': 'under',
  'worked-in': 'worked in', 'waits-on': 'waits on', settles: 'settles', 'tracked-by': 'followed by' };
const LK_IN = { source: 'came from it', about: 'about it', mentions: 'mentions it', related: 'related', with: 'with them', 'part-of': 'under it',
  'worked-in': 'worked in it', 'waits-on': 'waits on it', settles: 'settles it', 'tracked-by': 'followed by it' };
const LK_KIND = { call: 'call', thread: 'thread', mail: 'mail', doc: 'document', person: 'person', interaction: 'timeline', web: 'web',
  task: 'task', event: 'event', invoice: 'invoice', payment: 'payment', filing: 'filing', fact: 'fact', habit: 'habit' };

/* {kind, ws, id, part} of an address, as links.parse reads it. */
function lkParse(href) {
  if (/^https?:\/\//i.test(href)) return { kind: 'web', ws: '', id: href, part: '' };
  const m = /^swim:([a-z]+)\/([^#]+)(?:#(.*))?$/.exec(href || '');
  if (!m) return null;
  const lone = ['call', 'person', 'interaction'].includes(m[1]);
  const [ws, ...rest] = lone ? ['', m[2]] : m[2].split('/');
  return { kind: m[1], ws: m[1] === 'call' ? 'zero' : ws, id: lone ? m[2] : rest.join('/'), part: m[3] || '' };
}

/* Where a click on a line goes: a page's route, or a function to run. */
function lkTarget(href) {
  const n = lkParse(href);
  if (!n) return null;
  const at = (ws) => `#/w/${ws || S.route.wid}`;
  if (n.kind === 'web') return () => window.open(href, '_blank', 'noopener');
  if (['call', 'thread', 'mail', 'doc'].includes(n.kind)) return () => showSource(href);
  if (n.kind === 'person') return `${base()}/people/${n.id}`;
  if (n.kind === 'task') return `${at(n.ws)}/tasks/${n.id}`;
  if (n.kind === 'invoice') return `${at(n.ws)}/books/${n.id}`;
  if (n.kind === 'payment') return `${at(n.ws)}/books/payments`;
  if (n.kind === 'filing') return `${at(n.ws)}/books/filings`;
  if (n.kind === 'event') return `${at(n.ws)}/calendar`;
  return null;
}

function lkRow(x, way) {
  const n = lkParse(x.href) || { kind: '' };
  const how = way === 'in' ? LK_IN[x.rel] : LK_OUT[x.rel];
  const day = x.at ? fullDay(x.at.slice(0, 10)) : '';
  return `<button type="button" class="tl lkrow" data-lk="${esc(x.href)}" title="${esc(x.href)}">
    <span class="cond mu how">${esc(how || x.rel)}</span><span class="cond mu lkkind">${esc(LK_KIND[n.kind] || n.kind)}</span>
    <span class="what">${esc(x.title || x.href)}${n.part ? ` <small class="mu">#${esc(n.part)}</small>` : ''}</span>${day ? `<span class="cond mu when">${day}</span>` : ''}</button>`;
}

/* Draws the two lists into `el` (left empty when nothing links). `head` is the tag of the two headings. */
async function linksDraw(el, uri, head = 'span') {
  if (!el) return;
  let got;
  try { got = await api(`/ws/${S.route.wid}/links?of=${encodeURIComponent(uri)}&limit=30`); } catch { el.innerHTML = ''; return; }
  if (!el.isConnected) return;
  const part = (items, way, title, more) => (items.length ? `<${head} class="lkhead${head === 'span' ? ' mu' : ''}">${title}</${head}>
    <div class="lklist">${items.map((x) => lkRow(x, way)).join('')}${more ? `<div class="note">and ${more} more</div>` : ''}</div>` : '');
  el.innerHTML = got.out.length || got.in.length ? `<section class="stack lk">${part(got.out, 'out', 'Linked to', got.more.out)}${part(got.in, 'in', 'Mentioned in', got.more.in)}</section>` : '';
}

/* The same lists in a sheet, for a line that has no page of its own (a payment, a filing). */
function linksSheet(uri, title) {
  const box = overlay('linksmodal');
  box.innerHTML = `<div class="sourcesheet" role="dialog" aria-modal="true" aria-labelledby="lktitle">
    <div class="sourcetop"><h2 id="lktitle">${esc(title)}</h2><button type="button" data-lkclose aria-label="Close">Close</button></div>
    <div id="lksheet"><div class="mu">Looking…</div></div></div>`;
  const close = () => { box.remove(); document.removeEventListener('keydown', key); };
  const key = (e) => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', key);
  box.addEventListener('click', (e) => { if (e.target === box || e.target.closest('[data-lkclose]') || e.target.closest('[data-lk]')) close(); });
  linksDraw(box.querySelector('#lksheet'), uri).then(() => {
    const el = box.querySelector('#lksheet');
    if (el && !el.innerHTML) el.innerHTML = '<div class="note">Nothing links here yet.</div>';
  });
}

/* The address of a record of the workspace on screen. */
const lkRecord = (kind, id) => `swim:${kind}/${S.route.wid}/${id}`;

document.addEventListener('click', (e) => {
  const s = e.target.closest('[data-lksheet]');
  if (s) { const [kind, id] = s.dataset.lksheet.split('/'); e.preventDefault(); return linksSheet(lkRecord(kind, id), s.dataset.lktitle || kind); }
  const b = e.target.closest('[data-lk]');
  if (!b) return;
  e.preventDefault();
  const to = lkTarget(b.dataset.lk);
  if (typeof to === 'function') guard(to);
  else if (to) go(to);
});
