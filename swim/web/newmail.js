'use strict';
/* Cmd+M: a new email, written here and not through an agent. A sheet (the mail modal's look) holding the writer
   (mailwriter.js): the mailbox to send from with its signature, To, Cc and Bcc as chips, Subject, the text as it reads,
   its files (attached, dropped, an image pasted in place, uploaded to the workspace at once and sent by their ref,
   `uploads/<id>/<name>`, compose.write). Send counts down ten seconds; Save as draft, Later… and Send are the owner's
   click (POST /api/ws/<id>/emails).
   `draft`: a new email's draft from the Drafts view (mailfolders.js), loaded in the sheet; Save and Send write that
   draft again in its mailbox, or send it from there (POST …/mailfolders/drafts/save), its text as plain text and the
   mailbox's signature added there. */
const nmText = (html) => mwUnesc(String(html || '').replace(/<br\s*\/?>/gi, '\n').replace(/<\/(div|p|li|h\d|blockquote)>/gi, '\n').replace(/<[^>]+>/g, '')).replace(/\n{3,}/g, '\n\n').trim();
async function newMail(draft = null) {
  if ($('#mailmodal')) return;
  const wid = S.route.wid || 'zero';
  const box = overlay('mailmodal');
  box.innerHTML = `<div class="mailsheet mailform mwsheet" role="dialog" aria-modal="true" aria-labelledby="nmtitle">
    <h2 id="nmtitle">${draft ? 'Draft' : 'New email'}</h2><div class="mwhost"></div></div>`;
  const close = () => { box.remove(); document.removeEventListener('keydown', esc_, true); };
  const esc_ = (e) => { if (e.key === 'Escape' && !$('#latermodal') && !document.querySelector('.mwsug:not([hidden])')) { e.preventDefault(); close(); } };
  document.addEventListener('keydown', esc_, true);
  box.onclick = (e) => { if (e.target === box) close(); };
  const body = (f) => ({ account: f.account, to: f.to, cc: f.cc, bcc: f.bcc, subject: f.subject, html: f.html, sig: f.sig, attach: f.attach });
  const ok = (f) => {
    if (!f.to.length) throw new Error('Say who it goes to.');
  };
  const list = (x) => (Array.isArray(x) ? x : [x]).filter(Boolean);
  const keep = async (how, f) => {   /* the draft written again in its mailbox, or sent from there */
    await api(`/ws/${wid}/mailfolders/drafts/save`, 'POST', { do: how, account: draft.account, did: draft.did, to: f.to, cc: f.cc, bcc: f.bcc, subject: f.subject, body: nmText(f.html), attach: f.attach });
    close(); draft.done?.();
  };
  const w = mailWriter(box.querySelector('.mwhost'), draft ? {
    wid, mode: 'new', to: list(draft.to), cc: list(draft.cc), bcc: list(draft.bcc), html: mwHtmlOf(draft.body), subject: draft.subject || '', account: draft.account, sig: false,
    send: (f) => keep('send', f),
    extra: [
      { label: 'Save as draft', act: (f, wr) => guard(async () => { try { wr.busy(true, 'Saving…'); await keep('draft', f); } catch (x) { wr.note(x.message); wr.busy(false); } }) },
      { label: 'Cancel', act: close },
    ],
  } : {
    wid, mode: 'new', to: [], cc: [], bcc: [], html: '',
    send: async (f) => { await api(`/ws/${wid}/emails`, 'POST', { do: 'send', ...body(f) }); close(); },
    extra: [
      { label: 'Save as draft', act: (f, wr) => guard(async () => { try { ok(f); wr.busy(true, 'Saving…'); await api(`/ws/${wid}/emails`, 'POST', { do: 'draft', ...body(f) }); close(); } catch (x) { wr.note(x.message); wr.busy(false); } }) },
      { label: 'Later…', act: (f, wr) => { try { ok(f); } catch (x) { wr.note(x.message); return; } emLater(async (at) => { await api(`/ws/${wid}/emails`, 'POST', { do: 'later', at, ...body(wr.fields()) }); close(); }, ''); } },
      { label: 'Cancel', act: close },
    ],
  });
  if (draft) { const sel = box.querySelector('[data-from]'); if (sel) sel.disabled = true; }   /* the draft lives in its mailbox */
  w.focus();
}
