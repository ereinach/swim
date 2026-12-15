/* The Backlog: what is not for now, shown when the workspace has the Backlog panel switched on. An item leaves it
   by becoming a thread or by going on the calendar; until then its note holds its plan and its research, and
   `blocked_by` lists what it waits on, so each item shows what it unlocks.
   A task is a record (records.py) of one of three kinds: a goal, a group, or a task. They nest
   through `parent`: groups and tasks under a goal, tasks under a group, subtasks under a task.
   The steps of a thread's plan are task records too; they belong to their thread and are not listed here.
   Loaded before core.js, whose helpers ($, esc, api, go, base, guard) it uses when a page is drawn. */
'use strict';

const TK = { under: null, kind: 'task', all: [], threads: {}, events: [], when: false, sel: new Set(), last: null, drag: null };
const KINDS = { goal: 'Goal', group: 'Group', task: 'Task' };
const STATUS = { todo: 'To do', run: 'In progress', done: 'Done', block: 'Blocked' };
const NEXT = { todo: 'run', run: 'done', done: 'todo', block: 'todo' };
const MARK = { run: 'working', block: 'waiting', done: 'done' };
const TURN = { todo: 'Start it', run: 'Mark done', done: 'Reopen', block: 'Unblock' };
const hideDone = () => localStorage.getItem('tkdone') === '1';
const tpath = () => `/ws/${S.route.wid}/records/task`;
/* Goals and groups fold: a click on the title. A goal folded shows its groups only (its note and its own tasks
   hidden); a group folded hides its tasks. Kept per workspace in the browser. */
const foldKey = () => `tkfold:${S.route.wid}`;
const folded = () => new Set(JSON.parse(localStorage.getItem(foldKey()) || '[]'));
const isFolded = (id) => folded().has(id);
function setFold(ids, on) {
  const f = folded();
  ids.forEach((id) => (on ? f.add(id) : f.delete(id)));
  localStorage.setItem(foldKey(), JSON.stringify([...f].filter(byId)));
}
const foldable = () => TK.all.filter((r) => r.fields.kind !== 'task').map((r) => r.id);
const foldTitle = (r) => `<button class="tt fold" data-fold="${r.id}" aria-expanded="${!isFolded(r.id)}" title="${isFolded(r.id) ? 'Expand' : 'Collapse'}"><span class="chv">${ICON.chev}</span><span class="nm">${esc(r.fields.title)}</span></button>`;
/* A note's gist: its first paragraph that is not a heading, drawn as Markdown. The whole note is a click away. */
function noteLead(note) {
  for (const para of String(note || '').split(/\n\s*\n/)) {
    const text = para.split('\n').filter((l) => !/^\s*#{1,6}\s/.test(l)).join('\n').trim();
    if (text) return text;
  }
  return '';
}

async function tasksLoad() {
  const [all, threads, archived, events] = await Promise.all([api(tpath()), api(`/ws/${S.route.wid}/threads`), api(`/ws/${S.route.wid}/threads?archived=true`),
    api(`/ws/${S.route.wid}/records/event`)]);
  TK.events = events.filter((e) => e.fields.task);
  TK.all = all.filter((r) => !r.fields.plan).sort((a, b) => a.fields.order - b.fields.order || (a.id < b.id ? -1 : 1));
  TK.threads = Object.fromEntries([...archived, ...threads].map((t) => [t.id, t]));   /* a task's origin is often archived */
}
const under = (id) => TK.all.filter((r) => (r.fields.parent || null) === id);
const byId = (id) => TK.all.find((x) => x.id === id);
const waitsOn = (r) => (r.fields.blocked_by || []).map(byId).filter(Boolean);
const unlocks = (id) => TK.all.filter((r) => (r.fields.blocked_by || []).includes(id));
/* What a row says of its dependencies: what it still waits on (the first, and how many more), that it is unlocked
   once they are all done, and how many items wait on it. */
function deps(r) {
  const f = r.fields, on = waitsOn(r), left = on.filter((x) => x.fields.status !== 'done');
  const n = unlocks(r.id).filter((x) => x.fields.status !== 'done').length;
  const wait = !on.length || f.status === 'done' ? ''
    : !left.length ? `<span class="cond open" title="${esc(on.map((x) => x.fields.title).join(', '))}: done">Unlocked</span>`
    : `<button class="cond after" data-go="${base()}/tasks/${left[0].id}" title="Waits on: ${esc(left.map((x) => x.fields.title).join(', '))}">After ${esc(left[0].fields.title)}${left.length > 1 ? ` +${left.length - 1}` : ''}</button>`;
  return wait + (n && f.status !== 'done' ? `<span class="cond" title="${n === 1 ? 'One item waits' : `${n} items wait`} on it">Unlocks ${n}</span>` : '');
}
/* the next time on the calendar an item was put, as its row shows it */
function tkCalChip(r) {
  const mine = TK.events.filter((e) => e.fields.task === r.id && !e.fields.done).map((e) => e.fields.start).sort();
  return mine.length && r.fields.status !== 'done' ? `<span class="cond" title="On the calendar">${esc(alertWhen(mine[0]))}</span>` : '';
}
/* every task below one, however deep: what a goal's or a group's progress counts */
function below(id) {
  return under(id).flatMap((r) => (r.fields.kind === 'task' ? [r] : []).concat(below(r.id)));
}
function progress(id) {
  const all = below(id), done = all.filter((r) => r.fields.status === 'done').length;
  return all.length ? `<span class="cond">${done} of ${all.length}</span><span class="meter"><div style="width:${Math.round(100 * done / all.length)}%"></div></span>` : '';
}
/* The square on the left selects the row (shift for a range); at rest it shows the status, which the row's hover menu changes. */
const mark = (r) => `<button class="mk" data-pick="${r.id}" role="checkbox" aria-checked="${TK.sel.has(r.id)}" aria-label="Select ${esc(r.fields.title)}" title="${STATUS[r.fields.status]}: click to select">${MARK[r.fields.status] ? Life.icon(MARK[r.fields.status], { size: 10 }) : ''}<i></i></button>`;
/* what a row's hover menu holds beside its own: change the status, delete */
const more = (r) => `${r.fields.kind === 'task' ? `<button data-turn="${r.id}">${TURN[r.fields.status]}</button>` : ''}<button data-go="${base()}/tasks/${r.id}" title="Edit its title, note, kind and place">Edit</button><button class="adv" data-del="${r.id}" title="Delete it, and what is under it">Delete</button>`;
/* a due date as the row shows it: "Due Fri 14 Nov", and late when it has passed on a task not done */
function dueChip(f) {
  if (!f.due) return '';
  const d = new Date(f.due + 'T00:00'), today = new Date(new Date().toDateString());
  const late = f.status !== 'done' && d < today, same = d.getTime() === today.getTime();
  const day = same ? 'today' : d.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short', ...(d.getFullYear() !== today.getFullYear() ? { year: 'numeric' } : {}) });
  return `<span class="cond due${late ? ' late' : ''}" title="Due ${esc(f.due)}">${late ? 'Was due' : 'Due'} ${esc(day)}</span>`;
}
const adder = (r, what) => `<button class="add" data-add="${r.id}" aria-label="Add ${what} to ${esc(r.fields.title)}" title="Add ${what} here">+</button>`;

function taskRow(r, depth) {
  const f = r.fields, t = f.thread && TK.threads[f.thread];
  const kids = under(r.id);
  if (hideDone() && f.status === 'done' && !kids.some((k) => k.fields.status !== 'done')) return '';
  return `<div class="bk ${f.status}${TK.sel.has(r.id) ? ' sel' : ''}" data-id="${r.id}" draggable="true" style="padding-left:${14 + depth * 26}px">${mark(r)}
      <button class="tt" data-go="${base()}/tasks/${r.id}">${esc(f.title)}</button>
      ${f.status === 'block' ? '<span class="cond why">Blocked</span>' : ''}${deps(r)}${tkCalChip(r)}${dueChip(f)}
      ${t ? `<button class="cond" data-go="${base()}/t/${t.id}" title="${esc(t.title)}">${t.running ? `${agentName()} is on it` : 'Thread'}</button>`
        : f.origin && TK.threads[f.origin] ? `<button class="cond" data-go="${base()}/t/${f.origin}" title="Came up in: ${esc(TK.threads[f.origin].title)}">From a thread</button>` : ''}
      <span class="out">${!t && f.status !== 'done' ? `<button data-start="${r.id}" title="Start a thread on it">Start a thread</button><button data-sched="${r.id}" title="Put it on the calendar">Schedule</button>` : ''}${more(r)}</span>
      <span class="cond who">${f.owner === 'agent' ? agentName() : 'You'}</span>${adder(r, 'a subtask')}</div>
    ${kids.map((k) => taskRow(k, depth + 1)).join('')}`;
}
function groupBlock(g, depth, shut) {
  const rows = shut || isFolded(g.id) ? '' : under(g.id).map((r) => taskRow(r, depth + 1)).join('');
  return `<div class="bk group${shut || isFolded(g.id) ? ' shut' : ''}" data-id="${g.id}" draggable="true" style="padding-left:${14 + depth * 26}px">${foldTitle(g)}${progress(g.id)}<span class="out">${more(g)}</span>${adder(g, 'a task')}</div>${rows}`;
}
function goalBlock(g) {
  const kids = under(g.id), shut = isFolded(g.id), lead = noteLead(g.fields.note);
  const more_ = lead && lead.length < g.fields.note.trim().length;
  return `<div class="section goal ${g.fields.status}${shut ? ' shut' : ''}"><div class="bk goalhead" data-id="${g.id}" draggable="true">${foldTitle(g)}
      ${g.fields.status === 'done' ? '<span class="cond">Reached</span>' : ''}${progress(g.id)}<span class="out">${more(g)}</span>${adder(g, 'a task')}</div>
    ${!shut && lead ? `<div class="tklead doc">${md(lead)}${more_ ? `<button class="tkmore" data-go="${base()}/tasks/${g.id}">Read the whole note</button>` : ''}</div>` : ''}
    ${shut ? '' : kids.filter((r) => r.fields.kind === 'task').map((r) => taskRow(r, 0)).join('')}
    ${kids.filter((r) => r.fields.kind === 'group').map((r) => groupBlock(r, 0, shut)).join('')}</div>`;
}

async function tasks() {
  const arg = S.route.arg;
  await tasksLoad();
  if (S.route.page !== 'tasks' || S.route.arg !== arg) return;   /* the owner moved on while it loaded */
  if (arg === 'new') return taskForm(null);
  if (arg) { const r = TK.all.find((x) => x.id === arg); return r ? taskForm(r) : go(`${base()}/tasks`); }
  TK.sel = new Set([...TK.sel].filter(byId));
  const top = under(null);
  const goals = top.filter((r) => r.fields.kind === 'goal'), groups = top.filter((r) => r.fields.kind === 'group');
  const loose = top.filter((r) => r.fields.kind === 'task').map((r) => taskRow(r, 0)).join('');
  const done = TK.all.filter((r) => r.fields.kind === 'task' && r.fields.status === 'done').length;
  const folds = foldable(), allShut = folds.length && folds.every(isFolded);
  $('#main').innerHTML = `<div class="page" style="padding-left:10px">
    <div class="head" style="padding:0 14px 24px"><h1>Backlog</h1>
      <div class="inline">${folds.length ? `<button id="tkfold" aria-pressed="${!!allShut}">${allShut ? 'Expand all' : 'Collapse all'}</button>` : ''}${done ? `<button id="tkdone" aria-pressed="${hideDone()}">${hideDone() ? `Show done (${done})` : 'Hide done'}</button>` : ''}
        <button data-new="group">Add group</button><button data-new="goal">Add goal</button>
        <button class="pill" data-new="task" data-layer="ctrl" data-key="n">Add task</button></div></div>
    <div id="tksel"></div>
    <form id="tkquick" style="padding:0 14px 32px"><input class="field" id="tkq" placeholder="Add something for later, then press Enter" aria-label="Add a task to the backlog" autocomplete="off"></form>
    ${!TK.all.length ? `<div class="empty"><span>Nothing here yet. What is not for now goes here: add a goal, a group or a task, or ask ${esc(agentName())} to put something in the backlog. Each one leaves it as a thread, or on the calendar.</span></div>` : ''}
    ${goals.map(goalBlock).join('')}
    ${groups.map((g) => `<div class="section">${groupBlock(g, 0)}</div>`).join('')}
    ${loose ? `<div class="section">${goals.length || groups.length ? '<div class="label">Not in a goal or a group</div>' : ''}${loose}</div>` : ''}
    ${TK.all.length ? '<div class="bk tkloose" data-loose>Drop here to take it out of its goal or group</div>' : ''}</div>`;
  picked();
  $('#tkquick').onsubmit = (e) => { e.preventDefault(); guard(async () => {
    const title = $('#tkq').value.trim();
    if (!title) return;
    await api(tpath(), 'POST', { fields: { title, order: nextOrder(null) } });
    await tasks(); $('#tkq')?.focus();
  }); };
  if ($('#tkfold')) $('#tkfold').onclick = () => { setFold(foldable(), !allShut); tasks(); };
  if ($('#tkdone')) $('#tkdone').onclick = () => { localStorage.setItem('tkdone', hideDone() ? '0' : '1'); tasks(); };
}
/* An item leaves the backlog as a thread: its title and its note are the thread's first message. */
async function startThread(r) {
  const made = await api(`/ws/${S.route.wid}/threads`, 'POST', { text: [r.fields.title, r.fields.note].filter(Boolean).join('\n\n') });
  await api(`${tpath()}/${r.id}`, 'PATCH', { fields: { thread: made.id, status: r.fields.status === 'todo' ? 'run' : r.fields.status } });
  go(`${base()}/t/${made.id}`);
}
const nextOrder = (parent) => under(parent).reduce((m, r) => Math.max(m, r.fields.order), 0) + 1;

document.addEventListener('click', (e) => {
  if (S.route.page !== 'tasks') return;
  const turn = e.target.closest('[data-turn]'), add = e.target.closest('[data-add]'), fresh = e.target.closest('[data-new]'), start = e.target.closest('[data-start]');
  if (start) guard(() => startThread(byId(start.dataset.start)));
  const fold = e.target.closest('[data-fold]');
  if (fold) {   /* a group shown shut under a goal folded opens with its goal */
    const id = fold.dataset.fold, up = byId(id)?.fields.parent;
    if (up && isFolded(up)) setFold([up, id], false); else setFold([id], !isFolded(id));
    tasks();
  }
  const sched = e.target.closest('[data-sched]');
  if (sched) { TK.when = true; go(`${base()}/tasks/${sched.dataset.sched}`); }
  if (turn) guard(async () => {
    const r = TK.all.find((x) => x.id === turn.dataset.turn);
    await api(`${tpath()}/${r.id}`, 'PATCH', { fields: { status: NEXT[r.fields.status] } });
    await tasks();
  });
  const pick = e.target.closest('[data-pick]'), del = e.target.closest('[data-del]');
  if (pick) pickRow(pick.dataset.pick, e.shiftKey);
  if (del) guard(() => removeAll([del.dataset.del]));
  if (e.target.closest('[data-selclear]')) { TK.sel.clear(); picked(); }
  if (e.target.closest('[data-seldel]')) guard(() => removeAll([...TK.sel]));
  if (e.target.closest('[data-seldone]')) guard(async () => {
    for (const id of TK.sel) if (byId(id).fields.status !== 'done') await api(`${tpath()}/${id}`, 'PATCH', { fields: { status: 'done' } });
    TK.sel.clear(); await tasks();
  });
  if (add) { TK.under = add.dataset.add; TK.kind = 'task'; go(`${base()}/tasks/new`); }
  if (fresh) { TK.under = null; TK.kind = fresh.dataset.new; go(`${base()}/tasks/new`); }
});

/* ------------------------------------------------------------------ select, delete, drag and drop */
/* The selection lives in TK.sel and is drawn without a reload: the rows' class, and the bar above the list. */
function picked() {
  document.querySelectorAll('.bk[data-id]').forEach((row) => {
    row.classList.toggle('sel', TK.sel.has(row.dataset.id));
    row.querySelector('[data-pick]')?.setAttribute('aria-checked', TK.sel.has(row.dataset.id));
  });
  document.body.classList.toggle('tkpicking', TK.sel.size > 0);
  const bar = $('#tksel'), n = TK.sel.size;
  if (bar) bar.innerHTML = n ? `<div class="tkbar"><span>${n} selected</span><span class="mu">Drag one to move them all</span>
    <span class="inline"><button data-seldone>Mark done</button><button class="adv" data-seldel>Delete</button><button data-selclear>Clear</button></span></div>` : '';
}
function pickRow(id, range) {
  const rows = [...document.querySelectorAll('[data-pick]')].map((b) => b.dataset.pick);
  const from = rows.indexOf(TK.last), to = rows.indexOf(id), on = !TK.sel.has(id);
  const ids = range && from >= 0 ? rows.slice(Math.min(from, to), Math.max(from, to) + 1) : [id];
  ids.forEach((x) => (on ? TK.sel.add(x) : TK.sel.delete(x)));
  TK.last = id;
  picked();
}
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && S.route.page === 'tasks' && !S.route.arg && TK.sel.size && !e.target.closest('input, textarea')) { TK.sel.clear(); picked(); }
});
/* A confirm modal: resolves to true when the owner says yes. `verb` names the button; `danger` paints it red. */
function tkAsk(title, text, verb, danger = true) {
  return new Promise((done) => {
    const box = overlay('tkask');
    box.innerHTML = `<div class="mailsheet small" role="dialog" aria-modal="true" aria-labelledby="tkasktitle">
      <h2 id="tkasktitle">${esc(title)}</h2><p class="note">${esc(text)}</p>
      <div class="inline" style="justify-content:flex-end"><button data-ask="no">Cancel</button><button class="pill${danger ? ' danger' : ''}" data-ask="yes">${esc(verb)}</button></div></div>`;
    const close = (ok) => { box.remove(); document.removeEventListener('keydown', key, true); done(ok); };
    const key = (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(false); } };
    document.addEventListener('keydown', key, true);
    box.onclick = (e) => {
      if (e.target === box) return close(false);
      const b = e.target.closest('[data-ask]');
      if (b) close(b.dataset.ask === 'yes');
    };
    box.querySelector('[data-ask=yes]').focus();
  });
}
/* what is below one, however deep, itself first */
const tree = (id) => [id, ...under(id).flatMap((r) => tree(r.id))];
/* of the ids, the ones not already below another of them: moving or deleting those takes the rest along */
const tops = (ids) => ids.filter((id) => !ids.some((o) => o !== id && tree(o).slice(1).includes(id)));

/* Delete, with what is under it. A record others point to cannot go, so what waits on it is let go first
   and its dates on the calendar are removed with it. */
async function removeAll(ids) {
  const gone = [...new Set(tops(ids).flatMap(tree))], dates = TK.events.filter((e) => gone.includes(e.fields.task));
  const one = gone.length === 1 ? `"${byId(gone[0]).fields.title}"` : `these ${gone.length} items`;
  const what = `${gone.length > ids.length ? `${gone.length - tops(ids).length === 1 ? 'One item' : `${gone.length - tops(ids).length} items`} under it go too. ` : ''}${dates.length ? `${dates.length === 1 ? 'Its date' : `${dates.length} dates`} on the calendar go too. ` : ''}This cannot be undone.`;
  if (!(await tkAsk(`Delete ${one}?`, what, 'Delete'))) return false;
  for (const r of TK.all.filter((x) => (x.fields.blocked_by || []).some((b) => gone.includes(b))))
    await api(`${tpath()}/${r.id}`, 'PATCH', { fields: { blocked_by: r.fields.blocked_by.filter((b) => !gone.includes(b)) } });
  for (const e of dates) await api(`/ws/${S.route.wid}/records/event/${e.id}?scope=all`, 'DELETE');
  for (const id of gone.reverse()) await api(`${tpath()}/${id}`, 'DELETE');   /* below first */
  gone.forEach((id) => TK.sel.delete(id));
  await tasks();
  return true;
}

/* May these go under that one (null: stand on their own)? As the gate has it: a goal on its own, a group under a
   goal or on its own, a task under anything that is not below itself. */
function fits(ids, parent) {
  const p = parent && byId(parent);
  return ids.every((id) => {
    const k = byId(id).fields.kind;
    if (k === 'goal') return !p;
    if (k === 'group') return !p || p.fields.kind === 'goal';
    return !p || !tree(id).includes(parent);
  });
}
/* Put them under `parent`, before `at` (an id of its children) or at the end, and number the children again. */
async function move(ids, parent, at) {
  const rest = under(parent).filter((r) => !ids.includes(r.id)).map((r) => r.id);
  const i = at && rest.includes(at) ? rest.indexOf(at) : rest.length;
  const order = [...rest.slice(0, i), ...ids, ...rest.slice(i)];
  for (const [n, id] of order.entries()) {
    const f = byId(id).fields, fields = {};
    if (f.order !== n + 1) fields.order = n + 1;
    if ((f.parent || null) !== parent) fields.parent = parent;
    if (Object.keys(fields).length) await api(`${tpath()}/${id}`, 'PATCH', { fields });
  }
}
/* Merge them into one of their kind: its title stays, their titles and notes go to its note, what they waited on,
   what waits on them, their children, their thread and their dates become its own, and they go. */
async function tkMerge(ids, into) {
  const t = byId(into), f = t.fields, them = ids.map(byId);
  if (!(await tkAsk(`Merge ${them.length === 1 ? `"${them[0].fields.title}"` : `${them.length} items`} into "${f.title}"?`, `${them.length === 1 ? 'Its' : 'Their'} notes go into its note, and ${them.length === 1 ? 'it goes' : 'they go'}.`, 'Merge', false))) return;
  const note = [f.note, ...them.map((r) => `## ${r.fields.title}${r.fields.note ? `\n\n${r.fields.note}` : ''}`)].filter(Boolean).join('\n\n');
  const waits = [...new Set([...(f.blocked_by || []), ...them.flatMap((r) => r.fields.blocked_by || [])])].filter((x) => x !== into && !ids.includes(x));
  const dues = [f.due, ...them.map((r) => r.fields.due)].filter(Boolean).sort();
  const open = them.find((r) => r.fields.status !== 'done');
  await api(`${tpath()}/${into}`, 'PATCH', { fields: { note, due: dues[0] || null, thread: f.thread || them.find((r) => r.fields.thread)?.fields.thread || null,
    status: f.status === 'done' && open ? open.fields.status : f.status, ...(f.kind === 'task' ? { blocked_by: waits } : {}) } });
  for (const r of TK.all.filter((x) => x.id !== into && (x.fields.blocked_by || []).some((b) => ids.includes(b))))
    await api(`${tpath()}/${r.id}`, 'PATCH', { fields: { blocked_by: [...new Set(r.fields.blocked_by.map((b) => (ids.includes(b) ? into : b)))] } });
  for (const e of TK.events.filter((e) => ids.includes(e.fields.task))) await api(`/ws/${S.route.wid}/records/event/${e.id}`, 'PATCH', { fields: { task: into }, scope: 'all' });
  for (const id of ids) for (const k of under(id)) await api(`${tpath()}/${k.id}`, 'PATCH', { fields: { parent: into } });
  for (const id of ids) { await api(`${tpath()}/${id}`, 'DELETE'); TK.sel.delete(id); }
}

/* A drag takes the row, or the whole selection when the row is in it. Over a goal or a group that can hold them,
   the drop puts them in it; over another row, before or after it; held 3 seconds over one of their kind, a dotted
   border marches around it and the drop merges them into it. Below the list, the drop takes them out of their goal or group. */
const HOLD = 3000;
function dropAt(e) {
  const d = TK.drag, row = e.target.closest('.bk[data-id], [data-loose]');
  if (!row) return null;
  if (row.dataset.loose !== undefined) return fits(d.ids, null) ? { row, how: 'loose' } : null;
  const id = row.dataset.id, t = byId(id);
  if (d.ids.includes(id) || d.ids.some((x) => tree(x).includes(id))) return null;
  if (d.armed === id) return { row, how: 'merge' };
  if (t.fields.kind !== 'task' && fits(d.ids, id)) return { row, how: 'into' };
  if (!fits(d.ids, t.fields.parent || null)) return null;
  const box = row.getBoundingClientRect();
  return { row, how: e.clientY < box.top + box.height / 2 ? 'before' : 'after' };
}
const unmark = () => document.querySelectorAll('.bk.into, .bk.before, .bk.after, .bk.merge, .tkloose.into').forEach((x) => {
  x.classList.remove('into', 'before', 'after', 'merge'); x.querySelector('svg.ants')?.remove();
});
document.addEventListener('dragstart', (e) => {
  const row = S.route.page === 'tasks' && e.target.closest?.('.bk[data-id]');
  if (!row) return;
  const id = row.dataset.id;
  TK.drag = { ids: tops(TK.sel.has(id) ? [...TK.sel] : [id]), over: null, armed: null, timer: null };
  e.dataTransfer.effectAllowed = 'move';
  e.dataTransfer.setData('text/plain', TK.drag.ids.map((x) => byId(x).fields.title).join('\n'));
  document.body.classList.add('tkdrag');
  TK.drag.ids.forEach((x) => document.querySelector(`.bk[data-id="${x}"]`)?.classList.add('lifted'));
});
document.addEventListener('dragover', (e) => {
  const d = TK.drag;
  if (!d) return;
  const row = e.target.closest('.bk[data-id]'), id = row?.dataset.id || null;
  if (id !== d.over) {   /* a new row under the pointer: the 3 seconds start again */
    clearTimeout(d.timer); d.over = id; d.armed = null;
    const t = id && byId(id);
    if (t && !d.ids.includes(id) && d.ids.every((x) => byId(x).fields.kind === t.fields.kind && !tree(x).includes(id)))
      d.timer = setTimeout(() => { d.armed = id; }, HOLD);
  }
  const at = dropAt(e), now = at ? `${at.row.dataset.id}:${at.how}` : '';
  if (at) e.preventDefault();
  if (now === d.shown) return;   /* drawn again only when it changes, or the border would never march */
  d.shown = now;
  unmark();
  if (!at) return;
  at.row.classList.add(at.how === 'loose' ? 'into' : at.how);
  if (at.how === 'merge') at.row.insertAdjacentHTML('beforeend', '<svg class="ants" aria-hidden="true"><rect rx="10" ry="10"></rect></svg>');
});
document.addEventListener('drop', (e) => {
  const d = TK.drag, at = d && dropAt(e);
  if (!at) return;
  e.preventDefault();
  const t = at.row.dataset.id && byId(at.row.dataset.id);
  guard(async () => {
    if (at.how === 'merge') await tkMerge(d.ids, t.id);
    else if (at.how === 'loose') await move(d.ids, null, null);
    else if (at.how === 'into') await move(d.ids, t.id, null);
    else {
      const sibs = under(t.fields.parent || null).filter((r) => !d.ids.includes(r.id)), i = sibs.indexOf(t);
      await move(d.ids, t.fields.parent || null, at.how === 'before' ? t.id : sibs[i + 1]?.id);
    }
    await tasks();
  });
});
document.addEventListener('dragend', () => {
  if (!TK.drag) return;
  clearTimeout(TK.drag.timer); TK.drag = null;
  unmark();
  document.body.classList.remove('tkdrag');
  document.querySelectorAll('.bk.lifted').forEach((x) => x.classList.remove('lifted'));
});

/* ------------------------------------------------------------------ one task */
/* What a task of this kind may go under, as the gate has it: a goal under nothing, a group under a goal,
   a task under anything that is not below itself. */
function parents(kind, self) {
  const mine = new Set(self ? [self.id, ...(function all(id) { return under(id).flatMap((r) => [r.id, ...all(r.id)]); })(self.id)] : []);
  const out = [];
  (function walk(id, depth) {
    under(id).forEach((r) => {
      const ok = !mine.has(r.id) && (kind === 'task' || (kind === 'group' && r.fields.kind === 'goal'));
      if (ok) out.push([r.id, `${' '.repeat(depth)}${r.fields.title}${r.fields.kind === 'task' ? '' : ` (${KINDS[r.fields.kind].toLowerCase()})`}`]);
      walk(r.id, depth + 1);
    });
  })(null, 0);
  return kind === 'goal' ? [] : out;
}
function taskForm(r) {
  const f = r ? r.fields : { title: '', kind: TK.kind, status: 'todo', owner: 'you', note: '', parent: TK.under, blocked_by: [], thread: null, due: null };
  let waits = [...(f.blocked_by || [])];
  const t = f.thread && TK.threads[f.thread];
  const pick = (id, label, opts, cur) => `<label class="pf"><span class="mu">${label}</span><select class="field" id="${id}">${opts.map(([v, l]) => `<option value="${esc(v)}" ${v === (cur || '') ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select></label>`;
  const back = () => go(`${base()}/tasks`);
  $('#main').innerHTML = `<div class="page stack" style="max-width:720px">
    <div class="head" style="padding-bottom:8px"><h1>${r ? esc(f.title) : `New ${KINDS[f.kind].toLowerCase()}`}</h1>
      <div class="inline"><button id="cancel" data-layer="ctrl" data-key="c">Cancel</button><button class="pill" id="save" data-layer="ctrl" data-key="s">Save</button></div></div>
    <label class="pf"><span class="mu">Title</span><input class="field" id="f_title" value="${esc(f.title)}" autocomplete="off"></label>
    <div class="tkrow">${pick('f_kind', 'Kind', Object.entries(KINDS), f.kind)}${pick('f_status', 'Status', Object.entries(STATUS), f.status)}${pick('f_owner', 'Who does it', [['you', 'You'], ['agent', 'Main']], f.owner)}
      <label class="pf"><span class="mu">Due</span><input class="field" type="date" id="f_due" value="${esc(f.due || '')}"></label></div>
    <div id="f_where" class="stack"></div>
    <div class="pf"><span class="mu inline" style="justify-content:space-between">Notes, plan, research${r && f.note ? '<button id="f_edit">Edit</button>' : ''}</span>
      ${r && f.note ? `<div class="msg tknote" id="f_shown"><div class="body doc">${md(f.note)}</div></div>` : ''}
      <textarea class="field" id="f_note" style="min-height:${r && f.note ? 320 : 140}px${r && f.note ? ';display:none' : ''}" aria-label="Notes, plan, research" placeholder="What it means and what done looks like; then, as it grows, its plan and its research (markdown)"></textarea></div>
    ${r && f.kind !== 'goal' && f.status !== 'done' ? `<section class="stack" id="f_cal"><span class="mu">On the calendar</span>
      ${TK.events.filter((e) => e.fields.task === r.id).sort((a, b) => (a.fields.start < b.fields.start ? -1 : 1)).map((e) => `<div class="cond${e.fields.done ? ' mu' : ''}">${esc(alertWhen(e.fields.start))}${e.fields.done ? ', done' : ''}</div>`).join('')}
      <div class="inline"><input class="field" type="datetime-local" id="f_when" aria-label="When to do it" style="max-width:240px"><button class="outline" id="f_sched">Put it on the calendar</button></div></section>` : ''}
    ${r ? '<div id="f_links"></div>' : ''}
    ${r && unlocks(r.id).length ? `<section class="stack"><span class="mu">Unlocks</span>${unlocks(r.id).map((x) => `<button class="cond tklink" data-go="${base()}/tasks/${x.id}">${esc(x.fields.title)}${x.fields.status === 'done' ? ' (done)' : ''}</button>`).join('')}</section>` : ''}
    ${!r ? '' : `<div class="inline" style="justify-content:space-between">
      <span class="inline">${t ? `<button class="outline" data-go="${base()}/t/${t.id}">Open its thread</button>` : f.kind === 'goal' || f.thread ? '' : '<button class="outline" id="start">Start a thread on it</button>'}
        ${f.origin && TK.threads[f.origin] ? `<button class="outline" data-go="${base()}/t/${f.origin}" title="${esc(TK.threads[f.origin].title)}">The thread it came from</button>` : ''}</span>
      <button class="adv" id="remove">Delete</button></div>
      <div class="note">Added by ${esc(r.created.by === 'you' ? 'you' : r.created.by)}${r.updated.at !== r.created.at ? `, last changed by ${esc(r.updated.by === 'you' ? 'you' : r.updated.by)}` : ''}.</div>`}</div>`;
  $('#f_note').value = f.note;
  if (r) linksDraw($('#f_links'), lkRecord('task', r.id));
  if ($('#f_edit')) $('#f_edit').onclick = () => { $('#f_shown').style.display = 'none'; $('#f_edit').style.display = 'none'; $('#f_note').style.display = ''; $('#f_note').focus(); };
  if ($('#f_when') && TK.when) $('#f_when').focus();
  TK.when = false;
  if ($('#f_sched')) $('#f_sched').onclick = () => guard(async () => {
    const start = $('#f_when').value;
    if (!start) return $('#f_when').focus();
    if (!(await save())) return;
    await api(`/ws/${S.route.wid}/records/event`, 'POST', { fields: { title: $('#f_title').value.trim(), start, owner: 'you', alert: 0, task: r.id } });
    await tasks();
  });
  const where = () => {
    const kind = $('#f_kind').value, opts = parents(kind, r), cur = $('#f_parent') ? $('#f_parent').value : (f.parent || '');
    $('#f_where').innerHTML = kind === 'goal' ? '' : pick('f_parent', 'Under', [['', kind === 'group' ? 'No goal' : 'Nothing: straight in the backlog'], ...opts], opts.some(([v]) => v === cur) ? cur : '')
      + (kind === 'task' ? '<div class="pf" id="f_waits"></div>' : '');
    if (kind === 'task') waitsDraw();
  };
  /* What it waits on: one line each, with Remove, and a pick to add another. */
  const waitsDraw = () => {
    const box = $('#f_waits'), mine = new Set(r ? [r.id, ...(function all(id) { return unlocks(id).flatMap((x) => [x.id, ...all(x.id)]); })(r.id)] : []);
    const free = TK.all.filter((x) => x.fields.kind === 'task' && !mine.has(x.id) && !waits.includes(x.id));   /* not itself, nor what waits on it */
    box.innerHTML = `<span class="mu">Waits on</span>
      ${waits.map(byId).filter(Boolean).map((x) => `<div class="inline tkwait"><button class="cond tklink" data-go="${base()}/tasks/${x.id}">${esc(x.fields.title)}${x.fields.status === 'done' ? ' (done)' : ''}</button><button class="adv" data-unwait="${x.id}" aria-label="It no longer waits on ${esc(x.fields.title)}">Remove</button></div>`).join('')}
      ${free.length ? `<select class="field" id="f_wait" aria-label="Add what it waits on"><option value="">${waits.length ? 'And on…' : 'Nothing: add what it waits on'}</option>${free.map((x) => `<option value="${esc(x.id)}">${esc(x.fields.title)}</option>`).join('')}</select>` : waits.length ? '' : '<span class="cond mu">Nothing</span>'}`;
    box.querySelectorAll('[data-unwait]').forEach((b) => { b.onclick = () => { waits = waits.filter((id) => id !== b.dataset.unwait); waitsDraw(); }; });
    if ($('#f_wait')) $('#f_wait').onchange = () => { if ($('#f_wait').value) waits.push($('#f_wait').value); waitsDraw(); $('#f_wait')?.focus(); };
  };
  where();
  $('#f_kind').onchange = where;
  if (!r) $('#f_title').focus();
  $('#cancel').onclick = back;
  const read = () => {
    const kind = $('#f_kind').value, parent = ($('#f_parent') && $('#f_parent').value) || null;
    return { title: $('#f_title').value.trim(), kind, status: $('#f_status').value, owner: $('#f_owner').value, note: $('#f_note').value.trim(),
      parent, blocked_by: kind === 'task' ? waits : [], due: $('#f_due').value || null };
  };
  const save = async () => {
    const fields = read();
    if (!fields.title) { $('#f_title').focus(); return null; }
    if (r) return api(`${tpath()}/${r.id}`, 'PATCH', { fields });
    return api(tpath(), 'POST', { fields: { ...fields, order: nextOrder(fields.parent) } });
  };
  $('#save').onclick = () => guard(async () => { if (await save()) back(); });
  if ($('#remove')) $('#remove').onclick = () => guard(async () => { if (await removeAll([r.id])) back(); });
  if ($('#start')) $('#start').onclick = () => guard(async () => { const now = await save(); if (now) await startThread(now); });
}
