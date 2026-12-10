'use strict';
/* A change to Swim sent back as a pull request (a `contribute` block, swim/contribute.py): written by an agent in Swim's
   own repository, read and edited here by the owner, then opened on Swim's public GitHub with their click. The card says
   what the branch changes against the public main, or why it cannot go (commits made outside a thread, private/).
   Once open, the card links to it, and offers Update when the branch moved since. The token is the reports' one. */
const CTB = { state: {} };   /* per thread: what the branch changes and whether it may go, asked once per card */
const ctbKey = (t, m) => `ctb:${t.id}:${m.id}`;

function ctbLoad(t) {
  if (CTB.state[t.id] !== undefined) return;
  CTB.state[t.id] = null;
  api(bpath() + '/contribute').then((s) => { CTB.state[t.id] = s; ctbRedraw(); })
    .catch((e) => { CTB.state[t.id] = { ok: false, why: String(e.message || e) }; ctbRedraw(); });
}
function ctbRedraw() {
  const t = S.thread;
  if (!t) return;
  document.querySelectorAll('.block.contrib[data-block]').forEach((b) => {
    const m = t.messages.find((x) => `${t.id}:${x.id}` === b.dataset.block);
    if (m && m.contribute && !b.contains(document.activeElement)) b.outerHTML = contributeCard(t, m, m.contribute[0]);
  });
}

function contributeCard(t, m, c) {
  ctbLoad(t);
  const key = ctbKey(t, m), pr = c.pr, st = CTB.state[t.id], ed = c.dismissed ? null : rptEdit(key);
  const v = (f) => (ed && ed[f] != null ? ed[f] : c[f] || ''), off = c.dismissed ? 'disabled' : '';
  const moved = pr && st && st.ok && st.sha !== pr.sha;
  const files = (st && st.files) || (pr && pr.files) || [];
  const state = pr ? `Opened <a href="${esc(pr.url)}" target="_blank" rel="noopener">#${esc(pr.number)}</a>, last pushed ${esc(when(pr.at, true))}.${moved ? ' The branch moved since.' : ''}`
    : c.dismissed ? 'Not sent.' : '';
  const check = c.dismissed ? '' : st == null ? '<div class="mu cfiles">Checking the branch against the public repository…</div>'
    : !st.ok ? `<div class="cwhy">${esc(st.why || 'This branch cannot be sent.')}</div>`
    : `<details class="cfiles"><summary>${files.length} file${files.length === 1 ? '' : 's'} changed, ${st.commits} commit${st.commits === 1 ? '' : 's'}, against ${esc(st.repo)} ${esc(st.base)}</summary>${files.map((f) => `<div><code>${esc(f)}</code></div>`).join('')}</details>`;
  const token = c.dismissed || !st || st.ready ? '' : `<div class="rtoken">
      <div class="mu">To open it, Swim needs a GitHub token: a classic token with the public_repo scope (a fine-grained one cannot write to a public repository you are not a member of). <a href="${esc(st.token_url)}" target="_blank" rel="noopener">Make one</a>. It is the one reports use, kept in Settings → Keys and never given to an agent.</div>
      <div class="inline"><input type="password" data-ctoken placeholder="ghp_…" autocomplete="off" spellcheck="false"><button type="button" class="pill" data-cgo="token">Save the token</button></div></div>`;
  const can = st && st.ok && st.ready;
  const act = c.dismissed ? '' : !pr ? `<button type="button" class="pill yes" data-cgo="open" ${can ? '' : 'disabled'}>Open pull request</button><button type="button" class="pill" data-cgo="dismiss">Don't send</button>`
    : moved ? `<button type="button" class="pill yes" data-cgo="open" ${can ? '' : 'disabled'}>Update pull request</button>` : '';
  return `<div class="block card report contrib ${c.dismissed || (pr && !moved) ? 'asked' : ''}" data-block="${esc(bkey(t, m))}" data-ckey="${esc(key)}" role="group" aria-label="A pull request to Swim">
    <div class="lab">Pull request to Swim's public repository${ed ? ' · edited' : ''}</div>
    <label class="emrow"><span>Title</span><input data-cf="title" value="${esc(v('title'))}" ${off}></label>
    <textarea data-cf="body" rows="${Math.min(24, String(v('body')).split('\n').length + 1)}" ${off} aria-label="The pull request's text">${esc(v('body'))}</textarea>
    <div class="rctx"><span class="mu">Swim adds:</span> ${(c.context || []).map(esc).join(' · ')}</div>
    ${c.dismissed ? '' : `<div class="rtaken ${Object.keys(c.taken || {}).length ? '' : 'none'}">${esc(rptTaken(c))}</div>`}
    ${check}${token}
    <div class="inline">${act}${ed && !c.dismissed ? '<button type="button" class="pill" data-cundo>Undo my changes</button>' : ''}<span class="mu rstate">${state}</span></div></div>`;
}
const ctbFields = (b) => Object.fromEntries([...b.querySelectorAll('[data-cf]')].map((x) => [x.dataset.cf, x.value]));

document.addEventListener('input', (e) => {
  const b = e.target.closest('.block.contrib');
  if (!b || !e.target.matches('[data-cf]')) return;
  localStorage.setItem(b.dataset.ckey, JSON.stringify(ctbFields(b)));
  const lab = b.querySelector('.lab'); if (!lab.textContent.includes('edited')) lab.textContent += ' · edited';
});
document.addEventListener('click', (e) => {
  const x = e.target.closest('.block.contrib [data-cgo], .block.contrib [data-cundo]');
  if (!x || x.disabled) return;
  const b = x.closest('.block.contrib'), t = S.thread, m = t && t.messages.find((y) => `${t.id}:${y.id}` === b.dataset.block);
  if (!m) return;
  if (x.matches('[data-cundo]')) { localStorage.removeItem(b.dataset.ckey); b.outerHTML = contributeCard(t, m, m.contribute[0]); return; }
  const say = (s) => { const el = b.querySelector('.rstate'); if (el) el.textContent = s; };
  guard(async () => {
    const all = [...b.querySelectorAll('button, input, textarea')].filter((y) => !y.disabled);
    all.forEach((y) => { y.disabled = true; });
    try {
      if (x.dataset.cgo === 'token') {
        RPT.status = await api('/reports/token', 'POST', { token: b.querySelector('[data-ctoken]').value });
        delete CTB.state[t.id]; ctbRedraw(); return;
      }
      if (x.dataset.cgo === 'open') say('Pushing the branch and opening the pull request…');
      await api(bpath() + '/contribute', 'POST', { message: m.id, do: x.dataset.cgo, fields: ctbFields(b) });
      localStorage.removeItem(b.dataset.ckey);
      delete CTB.state[t.id];
      S.last = ''; await thread(false);
    } catch (err) { say(String(err.message || err)); } finally {
      if (b.isConnected) all.forEach((y) => { y.disabled = false; });
    }
  });
});
