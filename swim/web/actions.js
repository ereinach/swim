/* Actions: the changes a reply puts to the owner, each applied with a click (actions.py): a task, an event, an edit
   to a knowledge file, a person (new or in People) linked to the workspace. A thread made from a call is mostly one of these lists.
   Stays usable after the turn, like later. Grouped by kind (people, tasks, events, knowledge), each group with its own Apply all.
   Drawn by blockCard (blocks.js); uses its helpers and core.js's. */
'use strict';

// One group per kind, in this order: who it is about, then what to do, then when, then what to know.
const ACTION_GROUPS = [['person', 'People'], ['task', 'Tasks'], ['event', 'Events'], ['knowledge', 'Knowledge']];

function actionDetail(a) {
  if (a.kind === 'task') return [a.due && `due ${a.due}`, a.note].filter(Boolean).join(' · ');
  if (a.kind === 'event') return [a.start, a.alert && a.alert !== 'none' ? `alert ${a.alert} min before` : '', a.note].filter(Boolean).join(' · ');
  if (a.kind === 'knowledge') return a.replace ? `“${a.replace}” → “${a.with || ''}”` : (a.under ? `Under ${a.under}\n\n` : '') + (a.add || '');
  if (a.kind === 'person') return [!a.id && ['New in People', a.company, a.role].filter(Boolean).join(', '), a.note || (a.id && 'Link to this workspace')].filter(Boolean).join(' · ');
  return '';
}

function actionState(a, k) {
  if (a.done) return a.done === 'task' ? `<a class="cond" href="${base()}/tasks/${esc(a.id)}">Done</a>` : '<span class="cond">Done</span>';
  if (a.skipped) return '<span class="mu">Skipped</span>';
  return `<button type="button" class="pill" data-action="${k}">Apply</button><button type="button" class="pill no" data-actionskip="${k}">Skip</button>`;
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
