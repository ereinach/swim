/* Lessons: what a specialist changed in how it works because it learned (lessons.py), said where the owner looks.
   Under the reply of the turn that learned it: "<agent> learned: <what>", the files, Undo (`lessonLine`, thread.js).
   On the agent's page, "What it learned", the new ones marked (`lessonsSection`, `lessonsBind`, agents.js); opening
   the page counts them as seen. The counts (`lessons` on the workspace's /api/state entry) on the Agents tab of
   Preferences (`lessonCount`, prefs.js) and on each specialist's row (agents.js). */
'use strict';

const LESSONS = { shown: new Set() };   /* the lessons marked new on this visit: they stay marked while the page redraws */

/* The new lessons of one agent of the workspace on screen, or of all of them: a small count, or nothing. */
function lessonCount(aid) {
  const n = (ws() && ws().lessons) || {};
  const k = aid ? n[aid] || 0 : Object.values(n).reduce((a, b) => a + b, 0);
  return k ? `<span class="lessonn" title="${plural(k, 'new lesson')}: what it changed in how it works">${k}</span>` : '';
}

function lessonFiles(files) {
  return files && files.length ? `<span class="mu" title="${esc(files.join(', '))}">${esc(files.slice(0, 3).join(', '))}${files.length > 3 ? ` and ${files.length - 3} more` : ''}</span>` : '';
}

/* Under a specialist's reply: what it learned this turn. */
function lessonLine(t, m) {
  const l = m.lesson, aid = l.agent || t.agent_id;
  const what = l.what ? esc(l.what) : '<span class="mu">it changed how it works, without saying why</span>';
  return `<div class="lesson${l.undone ? ' gone' : ''}"><span><b>${esc(m.who)} learned:</b> ${what}</span>
    <span class="lessonmeta">${lessonFiles(m.learned)}<a href="${base()}/agents/${esc(aid)}">See all</a>${l.undone ? '<span class="mu">Undone</span>'
      : `<button type="button" class="fix" data-lessonundo="${esc(l.id)}" data-agent="${esc(aid)}" title="Put its brief, notes and skills back as they were before this turn">Undo</button>`}</span></div>`;
}

function lessonsSection(a) {
  const list = a.lessons || [];
  list.forEach((l) => { if (l.new) LESSONS.shown.add(l.id); });
  const rows = list.map((l) => `<div class="line${l.undone ? ' gone' : ''}"><span class="cond fix" style="flex:0 0 110px">${when(l.at)}</span>
      <span style="flex:3 1 0">${LESSONS.shown.has(l.id) && !l.undone ? '<span class="lessonnew">New</span> ' : ''}${l.what ? esc(l.what) : '<span class="mu">No reason given</span>'}</span>
      ${lessonFiles(l.files)}${l.thread ? `<a class="cond" href="${base()}/t/${esc(l.thread)}">Thread</a>` : ''}
      ${l.undone ? '<span class="mu">Undone</span>' : `<button class="fix" data-lessonundo="${esc(l.id)}" data-agent="${esc(a.id)}">Undo</button>`}</div>`).join('');
  return `<section class="stack"><h2>What it learned</h2>${rows ? `<div>${rows}</div>` : ''}
    <div class="note">${rows ? `Each time ${esc(a.name)} changed how it works (its brief, cheatsheet, notes or a skill), with why. Undo takes back all it changed in that turn.`
      : `Nothing yet. When your feedback changes how ${esc(a.name)} works, it shows here and under its reply.`}</div></section>`;
}

/* The page was seen: its new lessons count no more (a write only when one was new). */
function lessonsBind(a) {
  if ((a.lessons || []).some((l) => l.new)) api(`/ws/${S.route.wid}/agents/${a.id}/lessons/seen`, 'POST', {}).catch(() => {});
}

/* Undo, under a reply or on the agent's page: one listener for both, so a conversation drawn piece by piece needs no binding. */
document.addEventListener('click', (e) => {
  const b = e.target.closest && e.target.closest('[data-lessonundo]');
  if (!b) return;
  guard(async () => {
    if (!confirm('Undo this lesson? What the agent changed in its brief, notes and skills in that turn is put back.')) return;
    await api(`/ws/${S.route.wid}/agents/${b.dataset.agent}/lessons/${b.dataset.lessonundo}/undo`, 'POST', {});
    if (S.route.page === 'agents' && typeof agentPage === 'function') await agentPage(S.route.arg);
  });
});
