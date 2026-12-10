'use strict';
/* Cmd+M: a new email, written here and not through an agent. A small sheet (the mail modal's look) with the mailbox
   to send from, To, Cc, Subject and the text; Save as draft or Send are the owner's click (POST /api/ws/<id>/emails). */
async function newMail() {
  if ($('#mailmodal')) return;
  const wid = S.route.wid || 'zero';
  let boxes = [];
  try { boxes = await api(`/ws/${wid}/mailboxes`); } catch { /* the sheet says so below */ }
  const box = document.createElement('div');
  box.id = 'mailmodal';
  document.body.appendChild(box);
  const row = (f, label) => `<label class="emrow"><span>${label}</span><input data-nf="${f}" spellcheck="false" autocomplete="off"></label>`;
  box.innerHTML = `<form class="mailsheet mailform" role="dialog" aria-modal="true" aria-labelledby="nmtitle">
    <h2 id="nmtitle">New email</h2>
    <label class="emrow"><span>From</span><select data-nf="account">${boxes.length ? boxes.map((b) => `<option value="${esc(b.id)}">${esc(emBoxName(b))}</option>`).join('') : '<option value="">No mailbox ticked in this workspace</option>'}</select></label>
    ${row('to', 'To')}${row('cc', 'Cc')}${row('subject', 'Subject')}
    <textarea data-nf="body" rows="10" aria-label="The email's text" placeholder="Write here"></textarea>
    <div class="inline"><button class="pill yes" type="submit" data-do="send">Send</button><button type="button" class="pill" data-do="draft">Save as draft</button><button type="button" class="pill" data-do="later">Later…</button><button type="button" id="nmno">Cancel</button><span class="mu mailerr"></span></div></form>`;
  const close = () => { box.remove(); document.removeEventListener('keydown', esc_, true); };
  const esc_ = (e) => { if (e.key === 'Escape' && !$('#latermodal')) { e.preventDefault(); close(); } };
  document.addEventListener('keydown', esc_, true);
  box.onclick = (e) => { if (e.target === box) close(); };
  $('#nmno').onclick = close;
  const form = box.querySelector('form'), field = (f) => form.querySelector(`[data-nf="${f}"]`);
  const go = (how, at) => guard(async () => {
    const err = form.querySelector('.mailerr'), btns = form.querySelectorAll('[data-do]');
    err.textContent = ''; btns.forEach((b) => { b.disabled = true; });
    try {
      await api(`/ws/${wid}/emails`, 'POST', { do: how, at, account: field('account').value, to: field('to').value, cc: field('cc').value, subject: field('subject').value, body: field('body').value });
      close();
    } catch (x) { err.textContent = x.message; btns.forEach((b) => { b.disabled = false; }); }
  });
  form.onsubmit = (e) => { e.preventDefault(); go('send'); };
  form.querySelector('[data-do="draft"]').onclick = () => go('draft');
  form.querySelector('[data-do="later"]').onclick = () => emLater(async (at) => { await api(`/ws/${wid}/emails`, 'POST', { do: 'later', at, account: field('account').value, to: field('to').value, cc: field('cc').value, subject: field('subject').value, body: field('body').value }); close(); }, '');
  field('to').focus();
}
