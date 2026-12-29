/* Actions: the changes a reply puts to the owner, each applied with a click (actions.py): a task, a change to a task
   already there, an event, an edit to a knowledge file, a person (new or in People) linked to the workspace, a principle added or changed, a lesson (a line for a specialist's cheatsheet or a skill). A thread made
   from a call is mostly one of these lists. Each item has three buttons: its default (the verb the agent wrote as `do:`,
   else one per kind, `actionVerb`), Discuss (the item put in the message box, blocks.js's `data-discuss`) and Skip.
   Stays usable after the turn, like later. Grouped by kind (people, tasks, events, knowledge, principles), each group with its own Apply all.
   Drawn by blockCard (blocks.js); uses its helpers and core.js's. */
'use strict';

// One group per kind, in this order: who it is about, then what to do, then when, then what to know.
const ACTION_GROUPS = [['person', 'People'], ['task', 'New tasks'], ['change', 'Tasks to change'], ['event', 'Events'], ['knowledge', 'Knowledge'], ['principle', 'Principles'], ['lesson', 'Lessons']];
const STATUS_WORD = { todo: 'to do', run: 'in progress', done: 'done', block: 'blocked' };

/* The button's word: what clicking it does. */
function actionVerb(a) {
  if (a.do) return a.do;
  if (a.kind === 'task') return 'Add task';
  if (a.kind === 'event') return 'Add to calendar';
  if (a.kind === 'principle') return a.replace ? 'Change principle' : 'Add principle';
  if (a.kind === 'lesson') return a.skill ? 'Add to the skill' : 'Add to its cheatsheet';
  if (a.kind === 'person') return a.id ? 'Link' : 'Add to People';
  if (a.kind === 'change') return a.into ? 'Close duplicate' : a.status === 'done' ? 'Mark done'
    : a.status === 'todo' ? 'Back to todo' : a.status === 'block' ? 'Mark blocked' : a.status === 'run' ? 'Mark in progress' : 'Change it';
  return 'Apply';
}

function actionDetail(a) {
  if (a.kind === 'task') return [a.due && `due ${a.due}`, a.note].filter(Boolean).join(' · ');
  if (a.kind === 'change') return [a.into ? `merged into ${a.into}` : '', a.status && !a.into ? `status: ${STATUS_WORD[a.status] || a.status}` : '',
    a.due && `due ${a.due}`, a.owner && `owner: ${a.owner === 'you' ? 'you' : 'the agent'}`, a.parent && `under ${a.parent}`,
    a.blocked_by && `waits on ${a.blocked_by}`, a.note].filter(Boolean).join(' · ');
  if (a.kind === 'event') return [a.start, a.alert && a.alert !== 'none' ? `alert ${a.alert} min before` : '', a.note].filter(Boolean).join(' · ');
  if (a.kind === 'knowledge') return a.replace ? `“${a.replace}” → “${a.with || ''}”` : (a.under ? `Under ${a.under}\n\n` : '') + (a.add || '');
  if (a.kind === 'principle') return [a.replace && `in place of “${a.replace}”`, a.note, 'Every agent here follows it'].filter(Boolean).join(' · ');
  if (a.kind === 'lesson') return [a.skill ? `the ${a.skill} skill, under Lessons` : `${a.agent || 'a specialist'}'s cheatsheet`, a.note].filter(Boolean).join(' · ');
  if (a.kind === 'person') return [!a.id && ['New in People', a.company, a.role].filter(Boolean).join(', '), a.note || (a.id && 'Link to this workspace')].filter(Boolean).join(' · ');
  return '';
}

function actionState(a, k) {
  if (a.done) return a.done === 'task' ? `<a class="cond" href="${base()}/tasks/${esc(a.id)}">Done</a>` : '<span class="cond">Done</span>';
  if (a.skipped) return '<span class="mu">Skipped</span>';
  const said = actionVerb(a) + ': ' + a.title + (actionDetail(a) ? ' (' + actionDetail(a).replace(/\s+/g, ' ').slice(0, 300) + ')' : '');
  return `<button type="button" class="pill yes" data-action="${k}">${esc(actionVerb(a))}</button>`
    + `<button type="button" class="pill" data-discuss="${esc(said)}" title="Put it in the message box, to talk about it">Discuss</button>`
    + `<button type="button" class="pill no" data-actionskip="${k}">Skip</button>`;
}

function actionItem(a, k) {
  return `<li class="${a.done || a.skipped ? 'gone' : ''}">
      <span><b>${esc(a.title)}</b>
        <span class="mu">${esc(actionDetail(a))}</span>${a.error ? `<span class="err">${esc(a.error)}</span>` : ''}</span>
      <span class="do">${actionState(a, k)}</span></li>`;
}

function actionsCard(t, m) {
  const items = m.actions.map((a, k) => ({ a, k }));
  const known = ACTION_GROUPS.map(([kind]) => kind);
  const groups = [...ACTION_GROUPS, ...[...new Set(m.actions.map((a) => a.kind))].filter((x) => !known.includes(x)).map((x) => [x, x])];
  const several = new Set(m.actions.map((a) => a.kind)).size > 1;
  const left = m.actions.filter((a) => !a.done && !a.skipped).length;
  const parts = groups.map(([kind, label]) => {
    const mine = items.filter((x) => x.a.kind === kind);
    if (!mine.length) return '';
    const open = mine.filter((x) => !x.a.done && !x.a.skipped).length;
    return `<section class="group">
      <div class="head"><span class="kind">${esc(label)} · ${mine.length}</span>
        ${several && open > 1 ? `<button type="button" class="pill" data-action="kind:${esc(kind)}">Apply all ${open}</button>` : ''}</div>
      <ul>${mine.map((x) => actionItem(x.a, x.k)).join('')}</ul></section>`;
  }).join('');
  return `<div class="block actions" role="group" aria-label="Changes to apply" data-block="${esc(bkey(t, m))}">
    <div class="lab">To apply</div>
    ${parts}
    ${left > 1 ? '<div class="inline"><button type="button" class="pill yes" data-action="all">Apply all</button></div>' : ''}</div>`;
}

document.addEventListener('click', (e) => {
  const x = e.target.closest('[data-action], [data-actionskip]');
  if (!x || x.disabled) return;
  const o = owner(x);
  if (!o || !o.m) return;
  const skip = x.matches('[data-actionskip]'), v = skip ? x.dataset.actionskip : x.dataset.action;
  guard(async () => {
    x.closest('.block').querySelectorAll('button').forEach((b) => { b.disabled = true; });
    const kind = v.startsWith('kind:') ? v.slice(5) : null, item = v === 'all' || kind ? null : +v;
    try { await api(bpath() + '/actions', 'POST', { message: o.m.id, item, kind, skip }); }
    finally { S.last = ''; await thread(false); }
  });
});
