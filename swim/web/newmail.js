'use strict';
/* Cmd+M: a new email, written here and not through an agent. A small sheet (the mail modal's look) with the mailbox
   to send from, To, Cc, Subject, the text and its files; Save as draft or Send are the owner's click (POST /api/ws/<id>/emails).
   A file (Attach a file, or dropped or pasted on the sheet) is uploaded to the workspace at once, as a file brought into a
   thread is, and goes by its ref (`uploads/<id>/<name>`, compose.write). */
async function newMail() {
  if ($('#mailmodal')) return;
  const wid = S.route.wid || 'zero';
  let boxes = [];
  try { boxes = await api(`/ws/${wid}/mailboxes`); } catch { /* the sheet says so below */ }
  const box = overlay('mailmodal');
  const row = (f, label) => `<label class="emrow"><span>${label}</span><input data-nf="${f}" spellcheck="false" autocomplete="off"></label>`;
  box.innerHTML = `<form class="mailsheet mailform" role="dialog" aria-modal="true" aria-labelledby="nmtitle">
    <h2 id="nmtitle">New email</h2>
    <label class="emrow"><span>From</span><select data-nf="account">${boxes.length ? boxes.map((b) => `<option value="${esc(b.id)}">${esc(emBoxName(b))}</option>`).join('') : '<option value="">No mailbox ticked in this workspace</option>'}</select></label>
    ${row('to', 'To')}${row('cc', 'Cc')}${row('subject', 'Subject')}
    <textarea data-nf="body" rows="10" aria-label="The email's text" placeholder="Write here"></textarea>
    <div class="block email nmfiles"><div class="ematt" aria-label="Attachments"></div><div class="emwarn emsays" role="status"></div></div>
    <input type="file" multiple hidden data-nmpick>
    <div class="inline"><button type="button" class="pill" data-nmattach>Attach a file</button><button class="pill yes" type="submit" data-do="send">Send</button><button type="button" class="pill" data-do="draft">Save as draft</button><button type="button" class="pill" data-do="later">Later…</button><button type="button" id="nmno">Cancel</button><span class="mu mailerr"></span></div></form>`;
  const close = () => { box.remove(); document.removeEventListener('keydown', esc_, true); };
  const esc_ = (e) => { if (e.key === 'Escape' && !$('#latermodal')) { e.preventDefault(); close(); } };
  document.addEventListener('keydown', esc_, true);
  box.onclick = (e) => { if (e.target === box) close(); };
  $('#nmno').onclick = close;
  const form = box.querySelector('form'), field = (f) => form.querySelector(`[data-nf="${f}"]`);
  const files = [];   /* {ref, name, size} once uploaded; {name, size} while it uploads */
  const drawFiles = () => {
    form.querySelector('.ematt').innerHTML = files.map((f, i) => `<span class="emchip">${esc(f.name)}<span class="mu">${f.ref ? esc(emSize(f.size || 0)) : 'uploading…'}</span><button type="button" data-nmrm="${i}" aria-label="Take ${esc(f.name)} off" title="Take it off">×</button></span>`).join('');
    form.querySelector('.emsays').textContent = emWarn(field('body').value, files);
  };
  const add = async (list) => {
    for (const file of list) {
      const item = { name: file.name || 'pasted', size: file.size };
      files.push(item); drawFiles();
      try {
        const res = await fetch(`/api/ws/${wid}/uploads?name=${encodeURIComponent(item.name)}`, {
          method: 'POST', headers: { 'X-Swim': '1', 'Content-Type': file.type || 'application/octet-stream' }, body: file });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.detail || res.statusText);
        Object.assign(item, { ref: `uploads/${data.id}/${data.name}`, name: data.name, size: data.size });
      } catch (x) {
        files.splice(files.indexOf(item), 1);
        form.querySelector('.mailerr').textContent = `${item.name} could not be attached: ${x.message}`;
      }
      drawFiles();
    }
  };
  const pick = form.querySelector('[data-nmpick]');
  form.querySelector('[data-nmattach]').onclick = () => pick.click();
  pick.onchange = () => { add([...pick.files]); pick.value = ''; };
  form.addEventListener('click', (e) => { const rm = e.target.closest('[data-nmrm]'); if (rm) { files.splice(+rm.dataset.nmrm, 1); drawFiles(); } });
  form.addEventListener('dragover', (e) => { if (e.dataTransfer?.types?.includes('Files')) e.preventDefault(); });
  form.addEventListener('drop', (e) => { if (e.dataTransfer?.files?.length) { e.preventDefault(); add([...e.dataTransfer.files]); } });
  form.addEventListener('paste', (e) => { const got = [...(e.clipboardData?.files || [])]; if (got.length) { e.preventDefault(); add(got); } });
  field('body').addEventListener('input', drawFiles);
  const fields = () => {
    if (files.some((f) => !f.ref)) throw new Error('A file is still uploading: wait a moment.');
    return { account: field('account').value, to: field('to').value, cc: field('cc').value, subject: field('subject').value, body: field('body').value, attach: files.map((f) => f.ref) };
  };
  const go = (how, at) => guard(async () => {
    const err = form.querySelector('.mailerr'), btns = form.querySelectorAll('[data-do]');
    err.textContent = ''; btns.forEach((b) => { b.disabled = true; });
    try {
      await api(`/ws/${wid}/emails`, 'POST', { do: how, at, ...fields() });
      close();
    } catch (x) { err.textContent = x.message; btns.forEach((b) => { b.disabled = false; }); }
  });
  form.onsubmit = (e) => { e.preventDefault(); go('send'); };
  form.querySelector('[data-do="draft"]').onclick = () => go('draft');
  form.querySelector('[data-do="later"]').onclick = () => emLater(async (at) => { await api(`/ws/${wid}/emails`, 'POST', { do: 'later', at, ...fields() }); close(); }, '');
  field('to').focus();
}
