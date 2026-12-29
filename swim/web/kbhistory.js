/* The history of the knowledge base and the principles (kbhistory.py): who changed what, and Undo.
   kbHistory(wid, of, title, done) opens it over the page; `of` is "principles", "knowledge" or "knowledge/<file>".
   `done` runs after an Undo, so the page under it shows the text as it now is. */
const kbhDiff = (text) => text.split('\n').filter((l) => !/^(diff --git|index |--- |\+\+\+ |new file|deleted file|similarity|rename )/.test(l))
  .map((l) => `<span class="${l[0] === '+' ? 'add' : l[0] === '-' ? 'del' : l.startsWith('@@') ? 'at' : ''}">${esc(l)}</span>`).join('\n');

async function kbHistory(wid, of, title, done) {
  const box = overlay('kbhmodal');
  const close = () => box.remove();
  box.onclick = (e) => { if (e.target === box) close(); };
  box.addEventListener('keydown', (e) => { if (e.key === 'Escape') close(); });
  box.innerHTML = `<div class="mailsheet" role="dialog" aria-modal="true" aria-labelledby="kbhtitle">
    <div class="kbhtop"><h2 id="kbhtitle">History · ${esc(title)}</h2><button class="icon" data-kbhx aria-label="Close">×</button></div>
    <div class="mu">Each change, newest first, with the thread it was made from. Undo takes that one change back and nothing else; an Undo is a change too, so it can be undone.</div>
    <div class="kbhlist"><div class="mu">Reading the history…</div></div></div>`;
  box.querySelector('[data-kbhx]').onclick = close;
  const list = box.querySelector('.kbhlist'), q = `/ws/${wid}/kb-history?of=${encodeURIComponent(of)}`;
  const draw = async () => {
    let got;
    try { got = await api(q); } catch (err) { list.innerHTML = `<div style="color:var(--adv)">${esc(err.message)}</div>`; return; }
    list.innerHTML = got.changes.length ? got.changes.map((c) => `<div class="kbhrow" data-sha="${esc(c.sha)}">
        <div class="kbhline"><div><b>${esc(c.what)}</b>
          <div class="mu">${when(c.at)} · ${c.thread ? `from <a href="#/w/${esc(wid)}/t/${esc(c.thread)}" data-kbhgo>${esc(c.title || 'a thread')}</a>` : 'outside a thread'}${c.files.length > 1 ? ` · ${c.files.length} files` : ''}</div></div>
          <div class="inline"><button type="button" data-kbhsee>See</button><button type="button" class="pill" data-kbhundo>Undo</button></div></div>
        <div class="kbherr" hidden></div><pre class="kbhdiff" hidden></pre></div>`).join('')
      : '<div class="mu">No change kept yet.</div>';
  };
  list.onclick = (e) => guard(async () => {
    const row = e.target.closest('.kbhrow');
    if (e.target.closest('[data-kbhgo]')) return close();
    if (!row) return;
    const sha = row.dataset.sha, pre = row.querySelector('.kbhdiff'), err = row.querySelector('.kbherr');
    if (e.target.closest('[data-kbhsee]')) {
      if (!pre.hidden) { pre.hidden = true; return; }
      if (!pre.innerHTML) {
        const got = await api(`${q}&sha=${sha}`);
        pre.innerHTML = kbhDiff(got.diff) + (got.cut ? '\n…' : '');
      }
      pre.hidden = false;
    } else if (e.target.closest('[data-kbhundo]')) {
      try { await api(`/ws/${wid}/kb-history/undo`, 'POST', { of, sha }); } catch (x) {
        err.textContent = x.message; err.hidden = false;
        return;
      }
      await draw();
      if (done) done();
    }
  });
  await draw();
}
