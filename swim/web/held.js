/* Held answers: a reply's decision cards wait for each other.

   A reply may ask several things at once (a tradeoff and a questions block, a plan to approve and a question it depends
   on). Each card answered alone used to send its own message, and the agent took a turn on half the answers. Now an
   answer to a decision card is held while the same reply still has another one open, and the last answer sends them
   all as one message, in the order of the cards. Each held card says what it waits for, with Send now (what is held
   goes as it is) and Change it (the card comes back). A message typed in the box takes what is held along, before it.

   The decision cards are `DECIDE`, each comparison of products (shop.js) and each surface an agent drew; the rest (Fix it, Add to backlog, a habit, an
   action) acts at once. What is held is kept in the browser by thread and message (`held:<thread>:<message>`), so a
   reload keeps it, and only while the reply is the thread's last at rest (`live`). Answered by `answer` in blocks.js;
   the box adds it in dock.js and, on the phone, mobile.js. */
'use strict';

const DECIDE = ['questions', 'tradeoff', 'compare', 'revise', 'approve', 'confirm'];

/* the decision cards a reply holds, in the order they are drawn: Swim's kinds, then each surface by its index */
function decisionsOf(m) {
  return [...DECIDE.filter((k) => m[k]), ...(m.products ? shopSlots(m) : []), ...(m.surfaces || []).flatMap((s, k) => (s.error ? [] : [String(k)]))];
}
/* the held answers as one message, in the cards' order */
function heldJoin(m, held) {
  return decisionsOf(m).filter((k) => held[k]).map((k) => held[k]).join('\n\n');
}
/* the cards still open once `held` is */
const heldOpen = (m, held) => decisionsOf(m).filter((k) => !held[k]);

const heldKey = (t, m) => `held:${t.id}:${m.id}`;
function heldGet(t, m) {
  try { return JSON.parse(localStorage.getItem(heldKey(t, m)) || '{}') || {}; } catch { return {}; }
}
function heldPut(t, m, held) {
  try {
    if (Object.keys(held).length) localStorage.setItem(heldKey(t, m), JSON.stringify(held));
    else localStorage.removeItem(heldKey(t, m));
  } catch { /* no storage: nothing is held, each answer goes at once */ }
}
/* which decision card a clicked element belongs to: a surface by its slot, else the card's kind */
function heldSlot(el) {
  const s = el.closest('[data-surface]');
  if (s) return s.dataset.surface.slice(s.dataset.surface.lastIndexOf(':') + 1);
  const shop = el.closest('[data-shopslot]');   /* a comparison of products (shop.js) */
  if (shop) return shop.dataset.shopslot;
  const b = el.closest('.block');
  return (b && DECIDE.find((k) => b.classList.contains(k))) || '';
}
/* the thread's last reply, when it is at rest: the only one whose answers are held */
function heldReply(t) {
  const i = t ? t.messages.length - 1 : -1;
  return (i >= 0 && t.messages[i].role === 'agent' && live(t, i)) ? t.messages[i] : null;
}
/* a message the owner sends anyway, with what is held put before it */
function heldWith(t, text) {
  const m = heldReply(t), said = m ? heldJoin(m, heldGet(t, m)) : '';
  return said ? (text ? `${said}\n\n${text}` : said) : text;
}
function heldClear(t) {
  const m = heldReply(t);
  if (m) heldPut(t, m, {});
}

/* a decision card, or its answer held while it waits for the others */
function decideCard(t, m, i, slot, draw) {
  const held = live(t, i) ? heldGet(t, m) : {};
  if (!held[slot]) return draw();
  const n = heldOpen(m, held).length;
  return `<div class="block asked held" data-block="${esc(bkey(t, m))}" role="group" aria-label="Your answer, held">
    <div class="lab">Your answer · ${n ? `waits for the other ${n === 1 ? 'card' : n + ' cards'}` : 'not sent yet'}</div>
    <div class="said">${md(held[slot])}</div>
    <div class="inline"><button type="button" class="pill yes" data-heldsend>Send now</button><button type="button" class="pill" data-heldundo="${esc(slot)}">Change it</button></div></div>`;
}

document.addEventListener('click', (e) => {
  const x = e.target.closest('[data-heldsend], [data-heldundo]');
  const t = S.thread, m = heldReply(t);
  if (!x || x.disabled || !m) return;
  if (x.matches('[data-heldundo]')) {
    const held = heldGet(t, m);
    delete held[x.dataset.heldundo];
    heldPut(t, m, held);
    S.last = '';
    return guard(() => thread(false));
  }
  guard(async () => {
    x.disabled = true;
    await api(bpath() + '/messages', 'POST', { text: heldJoin(m, heldGet(t, m)) });
    heldPut(t, m, {});
    S.last = ''; await thread(false);
  });
});
