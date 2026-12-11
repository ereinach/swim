/* The solicitation policy (solicit.py), in Preferences → Mail & calls: the workspace's "looking for" lines, and in
   Zero each mailbox's switch with its trial, every workspace's lines, the questions and the log. */

const SOLICIT_DID = {
  shown: 'Let in', asked: 'Asked you', would_unsubscribe: 'Would unsubscribe', cannot_unsubscribe: 'Cannot unsubscribe by itself',
  unsubscribed: 'Unsubscribed', would_spam: 'Would mark as spam', spam: 'Marked as spam', failed: 'Did not go',
};

function solicitLine(l, tasks, i) {
  return `<div class="line" style="gap:8px;padding:4px 0" data-sline="${i}">
    <input class="field" data-k="text" value="${esc(l.text || '')}" placeholder="a great marketing agency" style="flex-grow:3">
    <input class="field" data-k="until" type="date" value="${esc(l.until || '')}" title="Ends on this day" style="width:150px">
    <select class="field" data-k="task" title="Ends when this task is done" style="width:180px"><option value="">No task</option>${tasks.map((t) => `<option value="${esc(t.id)}"${t.id === l.task ? ' selected' : ''}>${esc(t.title)}</option>`).join('')}</select>
    <input type="hidden" data-k="id" value="${esc(l.id || '')}">
    <button class="fix adv" data-sdrop="${i}">Remove</button></div>`;
}

async function solicitPrefs(wid) {
  const box = $('#wsolicit');
  if (!box) return;
  const s = await api(`/ws/${wid}/solicit`);
  box.hidden = false;
  let rows = s.lines.slice();
  const read = () => [...box.querySelectorAll('[data-sline]')].map((el) => Object.fromEntries([...el.querySelectorAll('[data-k]')].map((f) => [f.dataset.k, f.value])));
  const save = () => guard(async () => { rows = (await api(`/ws/${wid}/solicit/lines`, 'PUT', { lines: read() })).lines; draw(); });
  const zero = wid === 'zero';
  const draw = () => {
    box.innerHTML = `<h2>Solicitation policy</h2>
      <div class="note">What you are looking for${zero ? ' for yourself' : ' here'}, one line each: mail selling it is let in, the rest of what strangers sell you is fended off once you turn the policy on${zero ? ' below' : ' in Zero'}. A line may end on a day, or when a task is done.</div>
      <div>${rows.map((l, i) => solicitLine(l, s.tasks || [], i)).join('') || '<div class="mu">No line yet.</div>'}</div>
      <div><button class="fix" id="saddline">Add a line</button></div>
      ${zero ? solicitZero(s) : ''}`;
    box.querySelectorAll('[data-sline] [data-k]').forEach((f) => { f.onchange = save; });
    box.querySelectorAll('[data-sdrop]').forEach((b) => { b.onclick = () => { rows = read(); rows.splice(+b.dataset.sdrop, 1); box.querySelector(`[data-sline="${b.dataset.sdrop}"]`).remove(); save(); }; });
    $('#saddline').onclick = () => { rows = [...read(), { text: '', until: '', task: '' }]; draw(); const all = box.querySelectorAll('[data-k="text"]'); all[all.length - 1].focus(); };
    if (zero) solicitBind(box, wid);
  };
  draw();
}

function solicitZero(s) {
  const day = (iso) => (iso || '').slice(0, 10);
  const now = new Date().toISOString();
  const accs = s.accounts.map((a) => `<label class="line" style="gap:8px;padding:4px 0"><input type="checkbox" data-sacc="${esc(a.id)}"${a.on ? ' checked' : ''}>
      <span class="on">${esc(a.name)}</span><span class="mu">${a.on ? (a.trial > now ? `on since ${day(a.on)}; trial until ${day(a.trial)}: newsletters are only listed` : `on since ${day(a.on)}`) : 'off'}</span></label>`).join('');
  const others = s.workspaces.filter((w) => w.id !== 'zero' && w.lines.length).map((w) => `<div class="mu" style="padding:4px 0"><b>${esc(w.name)}</b>: ${w.lines.map((l) => `${esc(l.text)}${l.alive ? '' : ' (ended)'}`).join(' · ')}</div>`).join('');
  const asked = s.asked.map((q) => `<div class="line" style="align-items:flex-start;padding:8px 0;gap:8px">
      <span class="on">${esc(q.name || q.address)}</span><span class="mu" style="flex-grow:3;white-space:normal">${esc(q.address)}: ${q.subjects.map(esc).join(' · ')}${q.why ? `<br>${esc(q.why)}` : ''}</span>
      <button class="fix" data-sans="${esc(q.address)}" data-yes="1">Solicitation</button><button class="fix adv" data-sans="${esc(q.address)}" data-yes="">Not a solicitation</button></div>`).join('');
  const log = s.log.filter((e) => e.do !== 'asked').slice(0, 60).map((e) => `<div class="line" style="align-items:flex-start;padding:6px 0;gap:8px">
      <span class="on" style="min-width:160px">${esc(SOLICIT_DID[e.do] || e.do)}</span>
      <span class="mu" style="flex-grow:3;white-space:normal">${esc(e.name || e.address)} &lt;${esc(e.address)}&gt;, ${esc(day(e.at))}${e.messages.length ? `: ${e.messages.slice(-2).map((m) => esc(m.subject)).join(' · ')}` : ''}${e.line ? `<br>Answers “${esc(e.line)}”` : e.why ? `<br>${esc(e.why)}` : ''}</span>
      ${e.kept ? '<span class="mu">Kept</span>' : e.do === 'spam' && !e.undone ? `<button class="fix adv" data-slog="${esc(e.id)}" data-do="undo">Undo</button>` : e.do === 'shown' ? '' : `<button class="fix adv" data-slog="${esc(e.id)}" data-do="keep">Keep this sender</button>`}</div>`).join('');
  return `<h2 style="padding-top:20px">Mailboxes it acts on</h2>
    <div>${accs || '<div class="mu">No mailbox connected.</div>'}</div>
    <div class="note">Off until you tick a mailbox. From then on, after each fetch, mail from strangers (nobody in People, never written to, no reply of yours) is sorted once per sender. Receipts, codes and people wanting what a workspace is about are never touched. A newsletter no line asks for is unsubscribed by its one-click link, after a ${s.trial}-day trial where it is only listed here. Cold mail no line asks for is marked as spam (never deleted), only when the mailbox's own contacts could be read and it is not in them. Anything not sure is asked below.</div>
    ${others ? `<h2 style="padding-top:20px">The other workspaces' lines</h2>${others}` : ''}
    ${asked ? `<h2 style="padding-top:20px">Is it a solicitation?</h2>${asked}` : ''}
    <h2 style="padding-top:20px">What it did</h2>
    <div>${log || '<div class="mu">Nothing yet.</div>'}</div>`;
}

function solicitBind(box, wid) {
  box.querySelectorAll('[data-sacc]').forEach((c) => { c.onchange = () => guard(async () => {
    if (c.checked && !confirm('Turn the solicitation policy on for this mailbox? Swim will then unsubscribe from newsletters (after the trial) and mark cold emails as spam there, within its guards.')) { c.checked = false; return; }
    await api(`/ws/${wid}/solicit/accounts`, 'POST', { account: c.dataset.sacc, on: c.checked }); await solicitPrefs(wid);
  }); });
  box.querySelectorAll('[data-sans]').forEach((b) => { b.onclick = () => guard(async () => {
    await api(`/ws/${wid}/solicit/answer`, 'POST', { address: b.dataset.sans, solicitation: !!b.dataset.yes }); await solicitPrefs(wid);
  }); });
  box.querySelectorAll('[data-slog]').forEach((b) => { b.onclick = () => guard(async () => {
    await api(`/ws/${wid}/solicit/log/${b.dataset.slog}`, 'POST', { do: b.dataset.do }); await solicitPrefs(wid);
  }); });
}
