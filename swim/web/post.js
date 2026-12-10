'use strict';
/* A text an agent wrote for the owner to publish (a `post` block: a LinkedIn post, a tweet, a newsletter's
   paragraph). md() in core.js draws it as a card the owner edits in place: plain text, exactly as it will be
   pasted, since the sites a post goes to show no Markdown. What the owner types is kept in the browser, by the
   text as the agent wrote it, so a refresh or a reload keeps it; Copy takes the text, Undo goes back to the
   agent's. The title after the block's name says where it goes, and gives the length allowed there. */
const POST_MAX = { linkedin: 3000, x: 280, twitter: 280, bluesky: 300, threads: 500, mastodon: 500 };
const POST_SRC = new Map();   /* each card's key: the text as the agent wrote it */
const postKey = (text) => { let h = 7; for (const c of text) h = (h * 31 + c.codePointAt(0)) | 0; return 'post:' + (h >>> 0).toString(36); };
const postLen = (text) => [...text].length;
function postMax(title) {
  const word = String(title || '').toLowerCase().match(/[a-z]+/g) || [];
  const hit = word.find((w) => POST_MAX[w]);
  return hit ? POST_MAX[hit] : 0;
}
function postCount(text, max) {
  const n = postLen(text);
  return max ? `<span class="${n > max ? 'over' : ''}">${n} / ${max}</span>` : `${n} characters`;
}
function postCard(text, title) {
  const key = postKey(text), mine = localStorage.getItem(key), v = mine ?? text, max = postMax(title);
  POST_SRC.set(key, text);
  if (POST_SRC.size > 400) POST_SRC.delete(POST_SRC.keys().next().value);
  return `<div class="block post" role="group" aria-label="A text to publish${title ? `: ${esc(title)}` : ''}" data-block="${key}" data-max="${max}">
    <div class="lab">${title ? esc(title) : 'Post'}<span class="postedited">${mine != null ? ' · edited' : ''}</span></div>
    <textarea spellcheck="true" aria-label="The text to publish">${esc(v)}</textarea>
    <div class="inline"><button type="button" class="pill yes" data-postcopy>Copy</button>
      <button type="button" class="pill" data-postundo title="Back to the text as it was written" ${mine != null ? '' : 'hidden'}>Undo my changes</button>
      <span class="mu postcount">${postCount(v, max)}</span></div></div>`;
}
/* Drawn again with what the card holds now, without drawing the card again (the caret stays). */
function postShow(card) {
  const ta = card.querySelector('textarea'), src = POST_SRC.get(card.dataset.block), edited = src != null && ta.value !== src;
  card.querySelector('.postcount').innerHTML = postCount(ta.value, +card.dataset.max);
  card.querySelector('.postedited').textContent = edited ? ' · edited' : '';
  card.querySelector('[data-postundo]').hidden = !edited;
}
document.addEventListener('input', (e) => {
  const ta = e.target.closest('.block.post textarea');
  if (!ta) return;
  const card = ta.closest('.block.post'), src = POST_SRC.get(card.dataset.block);
  if (src != null && ta.value === src) localStorage.removeItem(card.dataset.block); else localStorage.setItem(card.dataset.block, ta.value);
  postShow(card);
});
document.addEventListener('click', (e) => {
  const b = e.target.closest('.block.post [data-postcopy], .block.post [data-postundo]');
  if (!b) return;
  const card = b.closest('.block.post'), ta = card.querySelector('textarea');
  if (b.matches('[data-postundo]')) {
    const src = POST_SRC.get(card.dataset.block);
    if (src == null) return;
    localStorage.removeItem(card.dataset.block);
    ta.value = src;
    postShow(card);
    return;
  }
  const done = () => { b.textContent = 'Copied'; setTimeout(() => { b.textContent = 'Copy'; }, 1500); };
  if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(ta.value).then(done, () => { ta.select(); document.execCommand('copy'); done(); });
  else { ta.select(); document.execCommand('copy'); done(); }
});
