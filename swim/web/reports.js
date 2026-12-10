'use strict';
/* A report to Swim's makers (a `report` block, swim/reports.py): a bug in Swim or a piece it lacks, written by an agent,
   read and edited here by the owner, then sent as an issue on Swim's GitHub, or added to one already there. Nothing goes
   without the owner's click. The card shows what Swim took out and what it adds, so the owner sees all that goes.
   What the owner types is kept in the browser until it goes. The token is pasted once, on the card. */
const RPT = { status: undefined, similar: {} };   /* the token's state, asked once; issues alike, by title */
const rptKey = (t, m, k) => `rpt:${t.id}:${m.id}:${k}`;
const rptEdit = (key) => JSON.parse(localStorage.getItem(key) || 'null');
const RPT_KIND = { bug: 'Bug', idea: 'Idea' };

function rptLoad() {
  if (RPT.status !== undefined) return;
  RPT.status = null;
  api('/reports').then((s) => { RPT.status = s; rptRedraw(); }).catch(() => { RPT.status = undefined; });
}
function rptSimilar(title) {
  if (!title || !(RPT.status || {}).ready || RPT.similar[title] !== undefined) return;
  RPT.similar[title] = null;
  api('/reports/similar?title=' + encodeURIComponent(title)).then((x) => { RPT.similar[title] = x; rptRedraw(); })
    .catch(() => { RPT.similar[title] = []; });
}
function rptRedraw() {
  const t = S.thread;
  if (!t) return;
  document.querySelectorAll('.block.report[data-block]').forEach((b) => {
    const m = t.messages.find((x) => `${t.id}:${x.id}` === b.dataset.block);
    if (m && m.reports && !b.contains(document.activeElement)) b.outerHTML = reportCard(t, m, m.reports[+b.dataset.rp], +b.dataset.rp);
  });
}
function rptTaken(r) {
  const n = Object.entries(r.taken || {});
  return n.length ? `Swim took out ${n.map(([w, c]) => (c > 1 ? `${c} × ${w}` : w)).join(', ')}.`
    : 'Swim found nothing private to take out. Read it once more: the repository will be public.';
}

function reportCard(t, m, r, k) {
  rptLoad();
  const key = rptKey(t, m, k), done = r.issue || r.dismissed, ed = done ? null : rptEdit(key);
  const v = (f) => (ed && ed[f] != null ? ed[f] : r[f] || ''), off = done ? 'disabled' : '', st = RPT.status || {};
  if (!done) rptSimilar(r.title);
  const like = !done && (RPT.similar[r.title] || []);
  const kind = v('kind') || 'bug';
  const fixed = r.fix ? `<a href="#/w/${encodeURIComponent(r.fix.wid)}/t/${encodeURIComponent(r.fix.tid)}">Being fixed</a> on your subscription.` : '';
  const fixBtn = r.fix || RPT.status == null ? '' : `<button type="button" class="pill" data-rgo="fix" ${st.fix ? '' : 'disabled'}
      title="${esc(st.fix ? 'A thread in Swim\'s own workspace researches this, then fixes it, on Opus 5.5 or Fable 5.2: your own subscription pays, and the fix can go back to Swim as a pull request.' : st.fix_why)}">Fix it</button>`;
  const state = r.issue ? `${r.issue.comment ? 'Added to' : 'Sent as'} <a href="${esc(r.issue.url)}" target="_blank" rel="noopener">#${esc(r.issue.number)}</a> on ${esc(when(r.at, true))}.`
    : r.dismissed ? 'Not sent.' : '';
  const token = done || st.ready || RPT.status == null ? '' : `<div class="rtoken">
      <div class="mu">To send it, Swim needs a GitHub token: a classic token with the public_repo scope, which also opens pull requests (a fine-grained one cannot write to a public repository you are not a member of). <a href="${esc(st.token_url)}" target="_blank" rel="noopener">Make one</a>. It is kept in Settings → Keys and never given to an agent.</div>
      <div class="inline"><input type="password" data-rtoken placeholder="ghp_…" autocomplete="off" spellcheck="false"><button type="button" class="pill" data-rgo="token">Save the token</button></div></div>`;
  return `<div class="block card report ${done ? 'asked' : ''}" data-block="${esc(bkey(t, m))}" data-rp="${k}" data-rkey="${esc(key)}" role="group" aria-label="A report to Swim's makers">
    <div class="lab">${RPT_KIND[kind] || 'Bug'} report to Swim's makers${ed ? ' · edited' : ''}</div>
    <label class="emrow"><span>Kind</span><select data-rf="kind" ${off}>${Object.entries(RPT_KIND).map(([x, l]) => `<option value="${x}" ${x === kind ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
    <label class="emrow"><span>Title</span><input data-rf="title" value="${esc(v('title'))}" ${off}></label>
    <label class="emrow"><span>Where</span><input data-rf="where" value="${esc(v('where'))}" ${off} spellcheck="false"></label>
    <textarea data-rf="body" rows="${Math.min(24, String(v('body')).split('\n').length + 1)}" ${off} aria-label="The report's text">${esc(v('body'))}</textarea>
    <div class="rctx"><span class="mu">Swim adds:</span> ${(r.context || []).map(esc).join(' · ')}</div>
    ${done ? '' : `<div class="rtaken ${Object.keys(r.taken || {}).length ? '' : 'none'}">${esc(rptTaken(r))}</div>`}
    ${like && like.length ? `<div class="rlike"><span class="mu">Already reported?</span>${like.map((i) => `<div class="inline"><a href="${esc(i.url)}" target="_blank" rel="noopener">#${i.number} ${esc(i.title)}</a><button type="button" class="pill" data-rgo="add" data-rnum="${i.number}">Add to it</button></div>`).join('')}</div>` : ''}
    ${token}
    <div class="inline">${done ? '' : `<button type="button" class="pill yes" data-rgo="send" ${st.ready ? '' : 'disabled'}>Send to GitHub</button><button type="button" class="pill" data-rgo="dismiss">Don't send</button>`}${fixBtn}
      ${ed && !done ? '<button type="button" class="pill" data-rundo>Undo my changes</button>' : ''}<span class="mu rstate">${[state, fixed].filter(Boolean).join(' ')}</span></div></div>`;
}
const rptFields = (b) => Object.fromEntries([...b.querySelectorAll('[data-rf]')].map((x) => [x.dataset.rf, x.value]));

document.addEventListener('input', (e) => {
  const b = e.target.closest('.block.report');
  if (!b || !e.target.matches('[data-rf]')) return;
  localStorage.setItem(b.dataset.rkey, JSON.stringify(rptFields(b)));
  const lab = b.querySelector('.lab'); if (!lab.textContent.includes('edited')) lab.textContent += ' · edited';
});
document.addEventListener('click', (e) => {
  const x = e.target.closest('.block.report [data-rgo], .block.report [data-rundo]');
  if (!x || x.disabled) return;
  const b = x.closest('.block.report'), t = S.thread, m = t && t.messages.find((y) => `${t.id}:${y.id}` === b.dataset.block);
  if (!m) return;
  if (x.matches('[data-rundo]')) { localStorage.removeItem(b.dataset.rkey); b.outerHTML = reportCard(t, m, m.reports[+b.dataset.rp], +b.dataset.rp); return; }
  const say = (s) => { const el = b.querySelector('.rstate'); if (el) el.textContent = s; };
  guard(async () => {
    const all = [...b.querySelectorAll('button, input, select, textarea')].filter((y) => !y.disabled);
    all.forEach((y) => { y.disabled = true; });
    try {
      if (x.dataset.rgo === 'token') {
        RPT.status = await api('/reports/token', 'POST', { token: b.querySelector('[data-rtoken]').value });
        RPT.similar = {}; rptRedraw(); return;
      }
      await api(bpath() + '/reports', 'POST', { message: m.id, item: +b.dataset.rp, do: x.dataset.rgo, number: +(x.dataset.rnum || 0), fields: rptFields(b) });
      localStorage.removeItem(b.dataset.rkey);
      S.last = ''; await thread(false);
    } catch (err) { say(String(err.message || err)); } finally {
      if (b.isConnected) all.forEach((y) => { y.disabled = false; });
    }
  });
});
