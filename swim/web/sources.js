'use strict';
/* Sources: a pointer is a link to a passage of a source (swim/sources.py), `swim:call/<id>#12-18` and the like.
   md() draws one as a link with `data-cite`; a click shows the passage here, with a way to the source itself.
   The owner reads every source, so the passage is asked of Zero, which reads all of them. */
async function showSource(ref) {
  const s = await api('/ws/zero/source?ref=' + encodeURIComponent(ref));
  const o = s.open || {};
  const to = o.thread ? `#/w/${o.workspace}/t/${o.thread}` : o.doc && !o.doc.startsWith('uploads/') ? `#/w/${o.workspace}/knowledge/${encodeURIComponent(o.doc)}`
    : o.mail ? `#/w/${o.workspace}/m/${encodeURIComponent(o.mail)}` : '';
  sourceSheet(s.title, [s.date, ref.includes('#') ? 'a passage' : 'the whole source'], s.text, to);
}
/* A skill a reply used (`skills` on the message, agents.used): its SKILL.md, in the same sheet. */
async function showSkill(path) {
  const s = await api(`/ws/${S.route.wid}/skills/file?path=` + encodeURIComponent(path));
  sourceSheet(s.name, ['the skill', path], s.text, '');
}
function sourceSheet(title, sub, text, to) {
  const box = overlay('sourcemodal');
  box.innerHTML = `<div class="sourcesheet" role="dialog" aria-modal="true" aria-labelledby="sourcetitle">
    <div class="sourcetop"><h2 id="sourcetitle">${esc(title)}</h2><button type="button" data-src="close" aria-label="Close">Close</button></div>
    <div class="mu cond">${sub.filter(Boolean).map(esc).join(' · ')}</div>
    <div class="sourcetext">${esc(text)}</div>
    ${to ? `<div><button type="button" class="pill" data-src="open">Open the source</button></div>` : ''}</div>`;
  const close = () => { box.remove(); document.removeEventListener('keydown', key); };
  const key = (e) => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', key);
  box.onclick = (e) => {
    const b = e.target.closest('[data-src]');
    if (e.target === box || (b && b.dataset.src === 'close')) close();
    else if (b && b.dataset.src === 'open') { close(); go(to); }
  };
}
document.addEventListener('click', (e) => {
  const a = e.target.closest('[data-cite], [data-skill]');
  if (!a) return;
  e.preventDefault();
  guard(() => a.dataset.skill ? showSkill(a.dataset.skill) : showSource(a.dataset.cite));
});
/* A link to a conversation in Gmail in a thread's message (an agent copied its address from the mailbox) opens it in Swim when Swim holds it,
   in the workspace on screen first (mail/find), else goes to Gmail as before. Not on the phone, which has no mail page. */
const GMAIL_ID = /^https:\/\/mail\.google\.com\/mail\/[^#]*#.+\/([0-9a-f]{12,20})$/i;
document.addEventListener('click', (e) => {
  const a = e.target.closest('.msg .body a[href^="https://mail.google.com/"]');   /* in what an agent wrote, never the mail page's own button */
  const id = a && !location.pathname.startsWith('/m') && !e.metaKey && !e.ctrlKey && !e.shiftKey && GMAIL_ID.exec(a.href)?.[1];
  if (!id || !S.route?.wid) return;
  e.preventDefault();
  e.stopPropagation();
  fetch(`/api/ws/${encodeURIComponent(S.route.wid)}/mail/find?id=${encodeURIComponent(id)}`, { headers: { 'X-Swim': '1' } })
    .then((r) => r.ok ? r.json() : null).catch(() => null)
    .then((c) => c ? go(`#/w/${c.workspace}/m/${encodeURIComponent(c.key)}`) : window.open(a.href, '_blank', 'noopener'));
}, true);
/* An interaction's pointers, under its line in a timeline. */
const citeLinks = (cite) => (cite || []).map((c, n) => /^https?:/.test(c)
  ? `<a href="${esc(c)}" target="_blank" rel="noopener">web</a>`
  : `<a class="cite" href="#" data-cite="${esc(c)}">source${cite.length > 1 ? ' ' + (n + 1) : ''}</a>`).join(' · ');
