'use strict';

/* Reply to a message, and quote a passage of it. A long reply often asks several things: the owner answers one message,
   or one passage of it, at a time. Under each of the agent's messages, a Reply icon; a text selected in a message shows
   a "Quote reply" button beside it. Either puts a chip above the message box (one per reply or passage, removable),
   and the next message starts with them, as a quote that points to the message (`swim:thread/<ws>/<tid>#<n>`,
   sources.py, 1-based): the agent reads which message or passage is answered, the owner sees it in the conversation,
   and a click on the pointer shows the message (sources.js). Kept per thread in the page, until sent or removed.
   On the phone too (web/m/), where a message swiped to the right is replied to, as in a messaging app, and the button
   shows under a passage selected with a long press (the system's own menu takes the space above it). */
const RPICON = '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 6 6v5"/></svg>';
const RP = new Map();   /* `<ws>/<tid>` → [{ i, quote }] */
const rpKey = () => (S.route.arg && (S.route.page === 'thread' || S.route.page === 'zero') ? `${S.route.wid}/${S.route.arg}` : '');   /* zero: the phone's chat */
const rpTouch = () => matchMedia('(pointer: coarse)').matches;
const rpList = () => RP.get(rpKey()) || [];
const rpFlat = (s, n) => { const x = String(s || '').replace(/[`*#>_]+/g, '').replace(/\s+/g, ' ').trim(); return x.length > n ? x.slice(0, n - 1) + '…' : x; };

/* The Reply icon under one of the agent's messages (thread.js). */
function replyActs(i) {
  return `<div class="rpacts"><button type="button" data-reply="${i}" title="Reply to this message" aria-label="Reply to this message">${RPICON}<span>Reply</span></button></div>`;
}

function replyAdd(i, quote) {
  const key = rpKey();
  if (!key || !S.thread || !S.thread.messages[i]) return;
  quote = (quote || '').trim();
  const list = rpList().filter((x) => !(x.i === i && x.quote === quote));
  list.push({ i, quote });
  RP.set(key, list);
  replyDraw();
  $('#say').focus();
}
function replyClear() { RP.delete(rpKey()); replyDraw(); }

/* The chips above the box: whom and what the next message answers. */
function replyDraw() {
  const box = $('#replies');
  if (!box) return;
  const t = S.thread && S.thread.id === S.route.arg ? S.thread : null;
  const list = t ? rpList().filter((x) => t.messages[x.i]) : [];
  const html = list.map((x, n) => {
    const m = t.messages[x.i];
    return `<span class="rpchip" title="${esc(x.quote || m.text || '')}">${RPICON}<span class="nm">${x.quote ? `“${esc(rpFlat(x.quote, 80))}”` : `${esc(m.who)}, ${hour(m.time)}: ${esc(rpFlat(m.text, 60))}`}</span>
      <button type="button" data-unreply="${n}" aria-label="Remove this reply">&times;</button></span>`;
  }).join('');
  if (box.dataset.html === html) return;
  box.dataset.html = html; box.innerHTML = html; box.hidden = !list.length;
  if (typeof fitChat === 'function') fitChat();
  if (typeof place === 'function') place();
}

/* The message as sent: the quotes first, then what the owner wrote. */
function replyWith(text) {
  const t = S.thread && S.thread.id === S.route.arg ? S.thread : null;
  const list = t ? rpList().filter((x) => t.messages[x.i]) : [];
  if (!list.length) return text;
  const parts = list.map((x) => {
    const m = t.messages[x.i], at = `[${m.who}, ${hour(m.time)}](swim:thread/${S.route.wid}/${t.id}#${x.i + 1})`;
    if (!x.quote) return `> Replying to ${at}: “${rpFlat(m.text, 120)}”`;
    return `> On ${at}:\n${x.quote.split('\n').map((l) => '> ' + l).join('\n')}`;
  });
  return [...parts, text].filter((x) => x.trim()).join('\n\n');
}

/* "Quote reply", beside a passage selected in one message of the conversation. */
const QB = { el: null, i: -1, quote: '' };
function quoteHide() { if (QB.el) QB.el.hidden = true; }
function quoteSelected() {
  const sel = window.getSelection();
  if (!sel || sel.isCollapsed || !sel.rangeCount || !rpKey() || !S.thread) return null;
  const el = (n) => (n && n.nodeType === 1 ? n : n && n.parentElement);
  const a = el(sel.anchorNode), b = el(sel.focusNode);
  const msg = a && a.closest('#main .msg[data-i]');
  if (!msg || !b || msg !== b.closest('.msg[data-i]') || !a.closest('.body') || !b.closest('.body')) return null;
  if (a.closest('textarea, input, [contenteditable="true"]')) return null;
  const quote = sel.toString().trim();
  return quote ? { i: +msg.dataset.i, quote, rect: sel.getRangeAt(0).getBoundingClientRect() } : null;
}
function quoteShow() {
  const got = quoteSelected();
  if (!got) return quoteHide();
  if (!QB.el) {
    QB.el = document.createElement('button');
    QB.el.type = 'button'; QB.el.id = 'quotereply'; QB.el.className = 'quotereply';
    QB.el.innerHTML = `${RPICON}<span>Quote reply</span>`;
    QB.el.title = 'Answer this passage in your next message';
    QB.el.onmousedown = QB.el.onpointerdown = (e) => e.preventDefault();   /* the selection stays while it is clicked */
    QB.el.onclick = () => { replyAdd(QB.i, QB.quote); quoteHide(); window.getSelection().removeAllRanges(); };
    document.body.append(QB.el);
  }
  Object.assign(QB, { i: got.i, quote: got.quote });
  const r = got.rect, below = rpTouch() || r.top <= 44;   /* on a phone, under it: the system's menu is above */
  const top = below ? Math.min(r.bottom + 10, window.innerHeight - 120) : r.top - 38;
  QB.el.style.top = `${Math.max(4, top)}px`;
  QB.el.style.left = `${Math.max(8, Math.min(window.innerWidth - 140, r.left + r.width / 2 - 60))}px`;
  QB.el.hidden = false;
}

if (typeof document === 'object') {
  document.addEventListener('mouseup', (e) => { if (!e.target.closest('#quotereply')) setTimeout(quoteShow, 0); });
  document.addEventListener('keyup', (e) => { if (e.shiftKey || e.key === 'Shift') quoteShow(); });
  let settle = 0;   /* a long press and its handles make no mouseup: the button shows once the selection rests */
  document.addEventListener('selectionchange', () => {
    if (QB.el && !QB.el.hidden && !quoteSelected()) quoteHide();
    if (rpTouch()) { clearTimeout(settle); settle = setTimeout(quoteShow, 350); }
  });
  /* Swipe a message to the right to reply to it. Vertical scrolling stays the browser's (touch-action: pan-y in reply.css). */
  const SW = { el: null, x: 0, y: 0, dx: 0, on: false };
  const swipeEnd = () => {
    if (!SW.el) return;
    const el = SW.el, done = SW.on && SW.dx >= 64;
    el.style.transition = 'transform .18s'; el.style.transform = ''; el.classList.remove('rpswipe', 'rpready');
    setTimeout(() => { el.style.transition = ''; }, 200);
    if (done) { replyAdd(+el.dataset.i, ''); if (navigator.vibrate) navigator.vibrate(10); }
    SW.el = null; SW.on = false;
  };
  document.addEventListener('touchstart', (e) => {
    if (e.touches.length > 1 && SW.el) { SW.dx = 0; swipeEnd(); return; }   /* a second finger: a gesture of two (the phone's quick bar), not a reply */
    const m = e.touches.length === 1 && e.target.closest('#main .msg[data-i]');
    if (!m || e.target.closest('pre, table, textarea, input, select, [data-surface], .block, .rwedit') || !rpKey()) return;
    if (!window.getSelection().isCollapsed) return;
    Object.assign(SW, { el: m, x: e.touches[0].clientX, y: e.touches[0].clientY, dx: 0, on: false });
  }, { passive: true });
  document.addEventListener('touchmove', (e) => {
    if (!SW.el) return;
    const dx = e.touches[0].clientX - SW.x, dy = e.touches[0].clientY - SW.y;
    if (!SW.on) {
      if (Math.abs(dy) > 10 && Math.abs(dy) > Math.abs(dx)) { SW.el = null; return; }   /* a scroll */
      if (dx < 12 || dx < Math.abs(dy) * 1.5) return;
      SW.on = true; SW.el.classList.add('rpswipe');
    }
    SW.dx = Math.max(0, Math.min(dx, 90));
    SW.el.style.transform = `translateX(${SW.dx}px)`;
    SW.el.classList.toggle('rpready', SW.dx >= 64);
  }, { passive: true });
  document.addEventListener('touchend', swipeEnd);
  document.addEventListener('touchcancel', () => { SW.dx = 0; swipeEnd(); });
  document.addEventListener('scroll', quoteHide, true);
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-reply]');
    if (b) return replyAdd(+b.dataset.reply, '');
    const x = e.target.closest('[data-unreply]');
    if (x) {
      const list = rpList();
      list.splice(+x.dataset.unreply, 1);
      RP.set(rpKey(), list);
      replyDraw();
      $('#say').focus();
    }
  });
}
