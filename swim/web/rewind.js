'use strict';

/* Rewind (rewind.py): what the owner does with a message they wrote, from the icons that show on it.
   Fork, on any of them: the message, as it is or changed, starts a new thread that knows the conversation before it.
   Edit and Delete, on the last one: the reply to it goes, and the conversation is taken back to before it.
   Edit and Fork open the message as a text to change, in its own place. */
const RWICON = {
  fork: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="7" r="2"/><path d="M6 7v10M18 9c0 5-12 3-12 8"/></svg>',
  edit: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/></svg>',
  del: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 7h14M10 7V4.5h4V7M7 7l1 12.5h8L17 7"/></svg>',
};
const rwOwn = (m) => m.role === 'user' && m.who !== 'Swim' && !m.call;
/* The icons of one message of the owner's (thread.js draws them beside its time). */
function youActs(t, m, i) {
  if (!rwOwn(m) || t.carrying) return '';
  let lastOwn = -1;
  for (let j = t.messages.length - 1; j >= 0 && lastOwn < 0; j--) if (rwOwn(t.messages[j])) lastOwn = j;
  const b = (what, title) => `<button type="button" data-rw="${what}" title="${title}" aria-label="${title}">${RWICON[what]}</button>`;
  return `<span class="rw" data-rwi="${i}">${b('fork', 'Start a new thread from this message')}${i === lastOwn ? b('edit', 'Edit and send again') + b('del', 'Delete this message and the reply to it') : ''}</span>`;
}
const rwPath = (i) => `/ws/${S.route.wid}/threads/${S.thread.id}/messages/${i}`;
const rwText = (m) => ((m.commands || []).map((c) => '!!' + c + ' ').join('') + (m.text || '')).trim();
/* The message as a text to change, in its place: Send again (the last one only), Start in a new thread, Cancel. */
function rwOpen(box, i, last) {
  if (box.querySelector('.rwedit')) return box.querySelector('textarea').focus();
  const m = S.thread.messages[i];
  box.classList.add('editing');
  box.insertAdjacentHTML('afterbegin', `<div class="rwedit"><textarea aria-label="Your message" rows="1"></textarea>
    <div class="inline">${last ? '<button type="button" class="pill" data-rwdo="edit" title="The reply to it is written again. The files stay as they are.">Send again</button>' : ''}<button type="button" class="${last ? '' : 'pill'}" data-rwdo="fork" title="A sub-thread that knows the conversation before this message. This thread stays as it is.">Start in a new thread</button><button type="button" data-rwdo="cancel">Cancel</button></div></div>`);
  const el = box.querySelector('textarea'), fit = () => { el.style.height = 'auto'; el.style.height = el.scrollHeight + 2 + 'px'; };
  el.value = rwText(m); el.oninput = fit; fit(); el.focus();
  const shut = () => { box.querySelector('.rwedit').remove(); box.classList.remove('editing'); };
  const run = (what) => guard(async () => {
    if (what === 'cancel') return shut();
    const text = el.value.trim();
    if (!text && !(m.files || []).length) return;
    box.querySelectorAll('.rwedit button').forEach((b) => { b.disabled = true; });
    try {
      if (what === 'fork') {
        const t = await api(rwPath(i) + '/fork', 'POST', { text });
        shut();
        location.hash = `#/w/${S.route.wid}/t/${t.id}`;
      } else {
        await api(rwPath(i), 'PUT', { text });
        S.last = ' '; await thread(false);
      }
    } finally { box.querySelectorAll('.rwedit button').forEach((b) => { b.disabled = false; }); }
  });
  box.querySelector('.rwedit').onclick = (e) => { const b = e.target.closest('[data-rwdo]'); if (b) run(b.dataset.rwdo); };
  el.onkeydown = (e) => {
    if (e.key === 'Escape') { e.stopPropagation(); shut(); }
    else if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); run(last && !e.shiftKey ? 'edit' : 'fork'); }   /* as in the box: Cmd sends, Cmd+Shift starts a new thread */
  };
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-rw]');
  if (!b || !S.thread) return;
  const i = +b.closest('.rw').dataset.rwi, box = b.closest('.msg'), what = b.dataset.rw;
  if (what !== 'del') return rwOpen(box, i, what === 'edit');
  guard(async () => {
    const answered = S.thread.messages.slice(i + 1).some((m) => m.role !== 'user') || S.thread.running;
    if (!confirm(answered ? 'Delete this message and the reply to it? The conversation goes back to before it. The files the agent changed stay as they are.' : 'Delete this message?')) return;
    await api(rwPath(i) + '/delete', 'POST');
    S.last = ' '; await thread(false);
  });
});
