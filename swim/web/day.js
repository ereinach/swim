/* The owner's day (swim/day.py): the morning box that asks for the day's goals, the page "My day" (#/day, alone,
   without the rail: a window of its own can show it), the take-over at :55 of each hour, and the guardian's voice.
   Every half minute while the owner is here, the page asks the server what to show (`/day/look`).
   Its settings are a group of the Guardian tab, in Settings only (dayPrefs). */
'use strict';

const DAY = { open: '', look: 0 };   /* the overlay on screen: 'morning' or 'hour' */

/* ------------------------------------------------------------ the line's marks: #workspace, +task, @person, *goal of the week */
/* The mark the caret is in, with what is typed after it, or null. A workspace is one word; a task or a person may
   be several, up to the next mark. */
function dayWord(el) {
  const upto = el.value.slice(0, el.selectionStart);
  const m = /(^|\s)(#)([\w-]*)$/.exec(upto) || /(^|\s)([+@*])([^#+@*\n]*)$/.exec(upto);
  return m ? { start: upto.length - m[3].length - 1, mark: m[2], word: m[3].toLowerCase() } : null;
}
/* The workspace a line names, for the tasks `+` lists: those of it, or of all. */
const dayLineWs = (line) => (/(^|\s)#([\w-]+)/.exec(line) || [])[2] || '';
async function dayHits(el, w) {
  const line = el.value.slice(0, el.selectionStart).split('\n').pop();
  if (w.mark === '#') return S.workspaces.filter((x) => (x.id + ' ' + x.name).toLowerCase().includes(w.word))
    .map((x) => ({ put: '#' + x.id, shown: '#' + x.id, about: x.name }));
  if (w.mark === '*') {
    const k = await api('/day/week').catch(() => ({ goals: [] }));
    return k.goals.filter((g) => !g.done && g.text.toLowerCase().includes(w.word.trim())).map((g) => ({ put: '*' + g.text, shown: '*' + g.text, about: 'goal of the week' }));
  }
  if (w.mark === '+') {
    const ws = dayLineWs(line);
    const tasks = await api(`/day/tasks?ws=${encodeURIComponent(ws)}&q=${encodeURIComponent(w.word.trim())}`).catch(() => []);
    return tasks.map((t) => ({ put: '+' + t.title, shown: '+' + t.title, about: `${t.workspace}${t.due ? ' · due ' + t.due : ''}`, ws: ws ? '' : t.workspace }));
  }
  const r = await api(`/people?q=${encodeURIComponent(w.word.trim())}&limit=8`).catch(() => ({ people: [] }));
  return r.people.map((p) => ({ put: '@' + p.name, shown: '@' + p.name, about: [p.company, p.role].filter(Boolean).join(' · ') }));
}
/* Hook a text box to its menu: the arrows move, Tab or Enter takes the one picked, Escape closes. */
function dayAttach(el, box) {
  const M = { hits: [], pick: 0, at: -1 };
  const close = () => { M.hits = []; box.hidden = true; };
  const draw = () => {
    if (!M.hits.length) return close();
    box.innerHTML = M.hits.map((c, i) => `<button type="button" role="option" data-i="${i}" aria-selected="${i === M.pick}" class="${i === M.pick ? 'on' : ''}"><b>${esc(c.shown)}</b><small>${esc(c.about)}</small></button>`).join('');
    box.hidden = false;
    if (el.tagName === 'INPUT') box.style.top = el.offsetTop + el.offsetHeight + 6 + 'px';   /* under its field */
    box.querySelectorAll('button').forEach((b) => { b.onmousedown = (e) => { e.preventDefault(); M.pick = +b.dataset.i; take(); }; });
  };
  const take = () => {
    const c = M.hits[M.pick];
    if (!c) return close();
    const end = el.selectionStart, rest = el.value.slice(end);
    const put = c.put + (rest.startsWith(' ') ? '' : ' ');
    let before = el.value.slice(0, M.at);
    if (c.ws) {   /* a task of another workspace, on a line that names none: the line names it */
      const cut = before.lastIndexOf('\n') + 1;
      before = before.slice(0, cut) + `#${c.ws} ` + before.slice(cut);
    }
    el.value = before + put + rest;
    el.selectionStart = el.selectionEnd = before.length + put.length;
    close();
  };
  el.addEventListener('input', async () => {
    const w = dayWord(el);
    if (!w) return close();
    const hits = await dayHits(el, w);
    if (dayWord(el)?.start !== w.start) return;   /* typed on while it was asked */
    M.hits = hits.slice(0, 8); M.at = w.start; M.pick = 0;
    draw();
  });
  el.addEventListener('blur', close);
  el.addEventListener('keydown', (e) => {
    if (!M.hits.length || e.isComposing) return;
    const n = M.hits.length;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { M.pick = (M.pick + (e.key === 'ArrowDown' ? 1 : n - 1)) % n; draw(); }
    else if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey)) take();
    else if (e.key === 'Escape') close();
    else return;
    e.preventDefault(); e.stopImmediatePropagation();
  }, true);
}
/* The day's box: one field a goal. Enter keeps the line and opens a new field under it (where the box saves each line
   at once, My day's, it is saved and the field is emptied); Backspace in an empty field removes it, the arrows move
   between them, a paste of several lines makes as many fields, Cmd+Enter (Ctrl+Enter) sends the box. */
const dayInput = (id) => `<div class="dayin"><div class="cmdmenu" id="${id}menu" role="listbox" hidden></div>
  <div class="daylines" id="${id}"></div></div>
  <div class="note">One goal a field: <b>Enter</b> keeps it and opens the next. <b>#</b> names its workspace, <b>+</b> a task of its backlog (or a new one), <b>@</b> someone of People, <b>*</b> the goal of the week it is under (or click it). Each line becomes a task due today. Start a line with <b>waiting</b> (or <b>attente</b>) when it waits on someone else.</div>`;
const dayFields = (root) => [...root.querySelectorAll('.dayline input')];
const dayLines = (el) => (el.tagName === 'TEXTAREA' ? el.value.split('\n') : dayFields(el).map((x) => x.value)).map((x) => x.trim()).filter(Boolean);
function dayHints(root) {
  dayFields(root).forEach((x, i) => { x.placeholder = i ? 'Next goal' : '#kestrel +Send the contract @Jane'; });
}
/* A new field, after `after` (an input) or last. */
function dayField(root, value = '', after = null) {
  const row = document.createElement('div');
  row.className = 'dayline';
  row.innerHTML = '<span class="ring" aria-hidden="true"></span><input type="text" spellcheck="true" autocomplete="off" aria-label="A goal for today">';
  const el = row.querySelector('input');
  el.value = value;
  if (after) after.closest('.dayline').after(row); else root.append(row);
  dayAttach(el, $('#' + root.id + 'menu'));
  el.addEventListener('focus', () => { root.last = el; });
  el.addEventListener('keydown', (e) => dayKey(root, el, e));
  el.addEventListener('paste', (e) => {
    const text = e.clipboardData?.getData('text') || '';
    if (!text.includes('\n')) return;
    e.preventDefault();
    const [first, ...more] = text.split(/\r?\n/).map((x) => x.trim());
    el.setRangeText(first, el.selectionStart, el.selectionEnd, 'end');
    let at = el;
    for (const line of more.filter(Boolean)) at = dayField(root, line, at);
    at.focus();
  });
  dayHints(root);
  return el;
}
/* The field under `el` when it is empty, else a new one there. */
function dayNext(root, el) {
  const next = el.closest('.dayline').nextElementSibling?.querySelector('input');
  return next && !next.value.trim() ? next : dayField(root, '', el);
}
const dayEnd = (el) => { el.focus(); el.selectionStart = el.selectionEnd = el.value.length; };
function dayKey(root, el, e) {
  if (e.isComposing) return;
  const all = dayFields(root), i = all.indexOf(el);
  if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); root.send?.(); return; }
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    if (!el.value.trim()) return;
    if (root.save) {   /* saved at once: the field is emptied for the next one */
      const line = el.value.trim();
      el.value = '';
      root.save(line).catch(() => { el.value = line; });
      return;
    }
    dayNext(root, el).focus();
  } else if (e.key === 'Backspace' && !el.value && all.length > 1) {
    e.preventDefault();
    el.closest('.dayline').remove();
    dayHints(root);
    dayEnd(all[i - 1] || all[i + 1]);
  } else if (e.key === 'ArrowUp' && i > 0) { e.preventDefault(); dayEnd(all[i - 1]); }
  else if (e.key === 'ArrowDown' && i < all.length - 1) { e.preventDefault(); dayEnd(all[i + 1]); }
}
/* Fill the box with `lines`, and an empty field to write the next. */
function dayFill(root, lines = []) {
  root.innerHTML = '';
  for (const line of lines) dayField(root, line);
  dayField(root);
}
/* A goal of the week clicked: the field last written in names it, or a new field does when that one already names one.
   The caret waits before the mark, for the todo to be written. */
function dayRef(root, text) {
  const all = dayFields(root);
  let el = root.last?.isConnected ? root.last : all[all.length - 1];
  if (/(^|\s)\*/.test(el.value)) el = dayNext(root, el);
  const was = el.value.replace(/\s+$/, '');
  el.value = (was ? was + ' ' : ' ') + '*' + text;
  el.focus();
  el.selectionStart = el.selectionEnd = was.length;
  root.last = el;
}

/* ------------------------------------------------------------ the goals, as a list to tick */
const dayTimes = (n) => (n ? `postponed ${n}×` : '');
/* The threads that work on a goal, and the agent's turns in each today. */
const dayThreads = (g) => ((g.threads || []).length ? `<ul class="daythreads">${g.threads.map((t) => `<li><a href="#/w/${esc(t.workspace)}/t/${esc(t.id)}" data-ws>${esc(t.title)}</a><span class="mu small num">${t.turns ? `${t.turns} turn${t.turns > 1 ? 's' : ''} today` : 'no turn today'}</span></li>`).join('')}</ul>` : '');
/* Switch a goal between an action and a waiting item, on My day only. */
const dayKind = (g, to) => `<button class="daykind" data-kind="${to}" data-kindof="${esc(g.id)}" data-on="${esc(g.on || '')}" title="${to === 'waiting' ? 'It waits on someone else: out of the day\'s count, carried by itself' : 'It is yours to do again'}">${to === 'waiting' ? 'Waiting' : 'To do'}</button>`;
const dayGoal = (g, pick) => `<li class="${g.done ? 'done' : ''}"><div class="daygoalrow"><label>
    <input type="checkbox" data-goal="${esc(g.id)}" ${g.done ? 'checked' : ''} ${pick && g.done ? 'disabled' : ''}>
    <span class="stack" style="gap:2px"><span>${esc(g.text)}</span>
      <span class="mu small"><a href="#/w/${esc(g.workspace)}" data-ws>${esc(g.name)}</a>${g.who.length ? ' · ' + g.who.map(esc).join(', ') : ''}${g.times ? ' · ' + dayTimes(g.times) : ''}${g.seen.length ? ` · <span class="dayseen">${g.seen.map(esc).join(' · ')}</span>` : ''}</span></span></label>${pick || g.done ? '' : dayKind(g, 'waiting')}</div>${dayThreads(g)}</li>`;
/* What waits on someone else: its own small section, with the days it has waited. */
const dayWaitDays = (n) => (n ? `waiting ${n} day${n > 1 ? 's' : ''}` : 'since today');
function dayWaiting(d, pick) {
  const ws = d.waiting || [];
  if (!ws.length) return '';
  return `<div class="daygroup daywaiting"><div class="dayweek"><b>Waiting on</b><span class="mu small num daytally">${ws.filter((g) => !g.done).length}</span></div>
    <ul class="daygoals">${ws.map((g) => `<li class="${g.done ? 'done' : ''}"><div class="daygoalrow"><label>
      <input type="checkbox" data-goal="${esc(g.id)}" data-on="${esc(g.on)}" ${g.done ? 'checked' : ''} ${pick && (g.done || g.on !== d.date) ? 'disabled' : ''}>
      <span class="stack" style="gap:2px"><span>${esc(g.text)}</span>
        <span class="mu small"><a href="#/w/${esc(g.workspace)}" data-ws>${esc(g.name)}</a>${g.who ? ' · on ' + esc(g.who) : ''} · <span class="num">${dayWaitDays(g.days)}</span></span></span></label>
      ${pick || g.done || g.on !== d.date ? '' : dayKind(g, 'action')}</div></li>`).join('')}</ul></div>`;
}
/* The day's list, grouped under the goals of the week, then what is under none. `pick`: in a sheet, where only the
   groups that hold something show and the week's goals are read, not changed. */
function dayGoals(d, pick) {
  const week = d.week?.goals || [];
  if (!d.goals.length && (pick || !week.length)) return '<div class="mu">Nothing on today\'s list yet.</div>';
  const ids = new Set(week.map((k) => k.id));
  const list = (gs) => (gs.length ? `<ul class="daygoals">${gs.map((g) => dayGoal(g, pick)).join('')}</ul>` : '');
  const groups = week.map((k) => {
    const under = d.goals.filter((g) => g.goal === k.id);
    if (pick && !under.length) return '';
    const n = under.filter((g) => g.done).length;
    return `<div class="daygroup${k.done ? ' done' : ''}"><div class="dayweek">${pick ? `<b>${dayMarks(k.text)}</b>` : `<label title="Tick it when the week's goal is reached"><input type="checkbox" data-week="${esc(k.id)}" ${k.done ? 'checked' : ''}><b>${dayMarks(k.text)}</b></label>`}
      <span class="mu small num daytally">${under.length ? `${n}/${under.length} today` : 'nothing today'}</span>
      ${pick ? '' : `<span class="dayweekdo"><button data-weekadd="${esc(k.text)}" title="Add a todo under this goal" aria-label="Add a todo under this goal">+</button><button data-weekdrop="${esc(k.id)}" title="Remove this goal of the week" aria-label="Remove this goal of the week">×</button></span>`}</div>
      ${list(under)}</div>`;
  }).join('');
  const rest = d.goals.filter((g) => !ids.has(g.goal));
  return groups + (rest.length ? `<div class="daygroup">${week.length ? '<div class="dayweek"><b class="mu">Other</b></div>' : ''}${list(rest)}</div>` : '');
}
/* The week's goals in a sheet: dayWeekLine, in daypeek.js. */

/* ------------------------------------------------------------ what is open from the days before: a list to pick from */
/* The goals carried from the last day, the nudges of what waits, and the tasks past their due day: once each. */
function dayBefore(d) {
  const tasks = new Set((d.unfinished || []).map((u) => u.task));
  return [...(d.carried || []).filter((c) => !c.task || !tasks.has(c.task)), ...(d.unfinished || [])];
}
/* A row that stands for tasks of the same title (`twins`, day._once): what it says, and its tasks one by one. */
const dayTwins = (u) => (u.twins?.length ? `${u.twins.length + 1} tasks with this title` : '');
const dayAll = (u) => [u.task, ...(u.twins || [])];
const dayMerge = (u) => (u.twins?.length ? api('/day/merge', 'POST', { workspace: u.workspace, task: u.task, twins: u.twins }) : null);
const dayBeforeList = (d) => {
  const before = dayBefore(d);
  return before.length ? `<div class="daybefore"><div class="mu cond">From previous days</div><ul>${before.map((u, i) => `<li data-task="${esc(u.task || '')}"><span>${esc(u.line)}${u.twins?.length ? ` <span class="mu small" title="Today merges them into one task">· ${dayTwins(u)}</span>` : ''}</span><span class="inline"><button class="outline daychip" data-pick="${i}" title="Put it on today">Today</button>${u.task ? `<button class="daytrash" data-unpick="${i}" title="Delete it from your days (it stays in its backlog, with no date)" aria-label="Delete">${ICON.trash}</button>` : ''}</span></li>`).join('')}</ul></div>` : '';
};

/* ------------------------------------------------------------ the morning box */
async function dayMorning() {
  if (DAY.open) return;
  DAY.open = 'morning';
  const d = await api('/day').catch(() => ({ carried: [] }));   /* the goals last evening carried here */
  const noweek = d.week && !d.week.goals.length;   /* the week's first box: it asks for the week's goals too */
  const box = overlay('dayover');
  box.innerHTML = `<div class="mailsheet daysheet" role="dialog" aria-modal="true" aria-labelledby="daytitle">
    <div class="mu cond">${new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}</div>
    ${d.fresh ? '<div class="dayfresh">A new day.</div>' : ''}
    ${noweek ? `<h2>What do you want out of this week?</h2><textarea class="field" id="dayweekbox" rows="3" spellcheck="true" placeholder="One goal a line. Leave empty for none.">${esc(d.week.left.join('\n'))}</textarea>
      ${d.week.left.length ? `<div class="note">${d.week.left.length} left open last week: keep, change or delete them.</div>` : ''}` : ''}
    <h2 id="daytitle">What will you get done today?</h2>
    ${dayWeekLine(d)}
    ${dayInput('daymorning')}
    ${dayBeforeList(d)}
    <div class="inline"><button class="pill" id="daygo">Start my day</button><button id="dayskip">Not now</button><button id="dayfree" title="Nothing takes over your screen today: no box, no take-over at :55, no evening review, no voice">Freestyle today</button></div></div>`;
  const el = $('#daymorning');
  dayFill(el);
  const before = dayBefore(d);
  box.querySelectorAll('[data-pick]').forEach((b) => {   /* one click: the line goes into today's box */
    b.onmousedown = (e) => e.preventDefault();
    b.onclick = () => {
      dayMerge(before[b.dataset.pick])?.catch(() => {});   /* tasks of one title: one task, the one the line names */
      const all = dayFields(el), last = all[all.length - 1];
      if (last.value.trim()) dayField(el, before[b.dataset.pick].line); else { last.value = before[b.dataset.pick].line; dayField(el); }
      b.closest('li').remove();
      if (!box.querySelector('[data-pick]')) box.querySelector('.daybefore')?.remove();
    };
  });
  box.querySelectorAll('[data-unpick]').forEach((b) => {   /* deleted from the days: its task loses its due day */
    b.onmousedown = (e) => e.preventDefault();
    b.onclick = () => guard(async () => {
      const u = before[b.dataset.unpick];
      for (const task of dayAll(u)) await api('/day/drop', 'POST', { workspace: u.workspace, task });
      box.querySelectorAll('.daybefore li').forEach((li) => { if (li.dataset.task === u.task) li.remove(); });
      if (!box.querySelector('[data-pick]')) box.querySelector('.daybefore')?.remove();
    });
  });
  box.querySelectorAll('[data-weekpick]').forEach((b) => {
    b.onmousedown = (e) => e.preventDefault();   /* the field keeps its focus */
    b.onclick = () => dayRef(el, b.dataset.weekpick);
    b.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); b.click(); } };
  });
  el.send = () => $('#daygo').click();
  if (noweek) $('#dayweekbox').focus(); else dayEnd(dayFields(el).pop());
  const done = () => { box.remove(); DAY.open = ''; };
  $('#daygo').onclick = () => guard(async () => {
    const lines = dayLines(el);
    if (!lines.length) return dayFields(el)[0].focus();
    const week = noweek ? dayLines($('#dayweekbox')) : [];
    if (week.length) await api('/day/week', 'POST', { lines: week });   /* first: the day's lines may name them */
    await api('/day/goals', 'POST', { lines });
    done();
    if (S.route.page === 'day') dayPage();
  });
  $('#dayskip').onclick = () => guard(async () => { await api('/day/skip', 'POST'); done(); });
  $('#dayfree').onclick = () => guard(async () => { await api('/day/freestyle', 'POST', { on: true }); done(); if (S.route.page === 'day') dayPage(); });
}

/* ------------------------------------------------------------ the evening review */
/* The day read back: what was done, what is open, the check-ins. A few words, and for each open goal: back on the
   next day (the default), postponed or abandoned. Wrap my day closes the day (no more take-overs); Keep working puts
   it off for the rest of the day, the owner wraps from My day. `asked`: shown by itself in the evening. */
async function dayEvening(asked, on = '') {
  if (DAY.open) return;
  DAY.open = 'evening';
  const d = await api('/day' + (on ? '?on=' + on : '')).catch(() => null);
  if (!d || !d.goals.length) { DAY.open = ''; return; }
  const done = d.goals.filter((g) => g.done), open = d.goals.filter((g) => !g.done);
  const was = d.review || { text: '', carry: open.map((g) => g.id), postpone: [] };
  const fate = (g) => (was.carry.includes(g.id) ? 'carry' : (was.postpone || []).includes(g.id) ? 'postpone' : 'drop');
  const fates = (g) => [['carry', 'Next day'], ['postpone', 'Postpone'], ['drop', 'Abandon']].map(([v, label]) => `<label><input type="radio" name="fate-${esc(g.id)}" data-fate="${esc(g.id)}" value="${v}" ${fate(g) === v ? 'checked' : ''}>${label}</label>`).join('');
  const box = overlay('dayover');
  box.innerHTML = `<div class="mailsheet daysheet" role="dialog" aria-modal="true" aria-labelledby="daytitle">
    <div class="mu cond">Evening review · ${done.length} of ${d.goals.length} done</div>
    <h2 id="daytitle">${open.length ? 'How did today go?' : 'Everything you set out to do is done.'}</h2>
    ${done.length ? `<ul class="daygoals">${done.map((g) => `<li class="done"><label><input type="checkbox" checked disabled><span class="stack" style="gap:2px"><span>${esc(g.text)}</span><span class="mu small">${esc(g.name)}</span></span></label></li>`).join('')}</ul>` : ''}
    ${open.length ? `<div class="stack" style="gap:8px"><div class="mu cond">Still open: back on your next day unless you postpone it (it waits at the bottom of My day, counted) or abandon it (it stays in its backlog, with no date)</div>
      <ul class="daygoals">${open.map((g) => `<li class="dayrow"><span class="stack" style="gap:2px"><span>${esc(g.text)}</span><span class="mu small">${esc(g.name)}${g.times ? ' · ' + dayTimes(g.times) : ''}${g.seen.length ? ` · <span class="dayseen">${g.seen.map(esc).join(' · ')}</span>` : ''}</span></span><span class="dayfate" role="radiogroup" aria-label="What becomes of it">${fates(g)}</span></li>`).join('')}</ul></div>` : ''}
    ${d.checkins.length ? `<div class="stack" style="gap:4px"><div class="mu cond">Your check-ins</div>${d.checkins.map((c) => `<div class="small"><span class="mu num">${esc(c.at.slice(11, 16))}</span> ${esc(c.text || '—')}</div>`).join('')}</div>` : ''}
    <textarea class="field" id="dayreview" rows="2" placeholder="A few words on the day: what helped, what got in the way…">${esc(was.text)}</textarea>
    <div class="inline"><button class="pill" id="dayreviewgo">Wrap my day</button><button id="dayreviewno">${asked ? 'Keep working' : 'Cancel'}</button></div></div>`;
  const finish = () => { box.remove(); DAY.open = ''; };
  $('#dayreview').focus();
  $('#dayreviewgo').onclick = () => guard(async () => {
    const picked = (v) => [...box.querySelectorAll(`[data-fate][value="${v}"]:checked`)].map((x) => x.dataset.fate);
    await api('/day/review', 'POST', { text: $('#dayreview').value.trim(), carry: picked('carry'), postpone: picked('postpone'), drop: picked('drop'), on: d.date });
    finish();
    if (S.route.page === 'day') dayPage();
  });
  $('#dayreviewno').onclick = () => guard(async () => { if (asked) await api('/day/skip?what=working', 'POST'); finish(); });
}

/* ------------------------------------------------------------ the take-over at :55 */
/* The goals that moved today first (done, a thread with turns, something Swim found), the rest after. */
const dayMoved = (g) => g.done || g.seen.length > 0 || (g.threads || []).some((t) => t.turns);
const dayMoving = (goals) => [...goals.filter(dayMoved), ...goals.filter((g) => !dayMoved(g))];
/* `hour` '': asked by the owner (Ctrl+T, daypeek.js): no countdown, not counted as the hour's, Escape closes it. */
async function dayHour(hour, hold) {
  if (DAY.open) return;
  DAY.open = 'hour';
  const d = await api('/day').catch(() => null);
  if (!d) { DAY.open = ''; return; }
  if (hour) api('/day/shown', 'POST', { hour }).catch(() => {});
  const box = overlay('dayover');
  box.innerHTML = `<div class="mailsheet daysheet" role="dialog" aria-modal="true" aria-labelledby="daytitle">
    <div class="mu cond">${hour ? esc(hour) + ':55' : new Date().toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })} · Today's goals</div>
    <h2 id="daytitle">Where are you?</h2>
    ${d.goals.length ? `<ul class="daygoals">${dayMoving(d.goals).map((g) => dayGoal(g, true)).join('')}</ul>` : '<div class="mu">Nothing on today\'s list yet.</div>'}
    <textarea class="field" id="dayanswer" rows="2" placeholder="A few words: done, stuck, switched to something else…"></textarea>
    <div class="inline"><button class="pill" id="daysave" disabled>Save</button><button id="dayclose" disabled>Close</button><span class="mu" id="dayhold"></span><button class="daystatsbtn" id="daystatsgo">Stats</button></div></div>`;
  const done = () => { box.remove(); DAY.open = ''; clearInterval(timer); if (typeof PEEK === 'object') PEEK.d = null; };
  let left = hold;
  const count = () => {
    $('#dayhold').textContent = left > 0 ? `${left} s` : '';
    if (left <= 0) { $('#daysave').disabled = false; $('#dayclose').disabled = false; clearInterval(timer); }
    left -= 1;
  };
  const timer = setInterval(count, 1000);
  count();
  $('#dayanswer').focus();
  /* Escape does nothing while it holds */
  box.addEventListener('keydown', (e) => { if (e.key === 'Escape' && left > 0) e.preventDefault(); else if (e.key === 'Escape' && !hour) done(); });
  $('#daysave').onclick = () => guard(async () => {
    const ticked = [...box.querySelectorAll('[data-goal]:checked:not(:disabled)')].map((x) => x.dataset.goal);
    await api('/day/checkin', 'POST', { text: $('#dayanswer').value.trim(), done: ticked, on: d.date });
    done();
    if (S.route.page === 'day') dayPage();
  });
  $('#dayclose').onclick = done;
  $('#daystatsgo').onclick = dayStatsOpen;
  box.querySelectorAll('[data-ws]').forEach((a) => { a.onclick = (e) => {   /* a thread or a workspace, once it may close */
    e.preventDefault();
    if (left > 0) return;
    done();
    go(a.getAttribute('href'));
  }; });
}

/* ------------------------------------------------------------ the guardian's voice: the system's own */
function daySay(words) {
  if (!words || !('speechSynthesis' in window) || muted()) return;   /* the mute switch (chime.js) */
  const u = new SpeechSynthesisUtterance(words);
  if (/[àâçéèêëîïôûùœ]|\b(tu|vous|ton|ta|tes|le|la|les|est|pas)\b/i.test(words)) u.lang = 'fr-FR';
  speechSynthesis.cancel();
  speechSynthesis.speak(u);
  const note = document.createElement('div');
  note.className = 'daysaid';
  note.setAttribute('role', 'status');
  note.innerHTML = `<span class="mu cond">Guardian</span><span>${esc(words)}</span>`;
  note.onclick = () => note.remove();
  document.body.appendChild(note);
  setTimeout(() => note.remove(), 20000);
}

/* ------------------------------------------------------------ what to show now */
async function dayLook(first) {
  if (document.hidden || DAY.open) return;
  if (!first && (!document.hasFocus() || Date.now() - dashInput > 120000 || Soup.on())) return;   /* dashboard.js, soup.js */
  if (S.route.page === 'day') return dayPage();   /* the day's own window shows the list: no overlay over it */
  const r = await api(`/day/look?calling=${typeof voiceLive === 'function' && voiceLive() ? 'true' : 'false'}`).catch(() => null);
  if (!r) return;
  if (r.morning) dayMorning();
  else if (r.hour) dayHour(r.hour, r.hold);
  else if (r.evening) dayEvening(true);
  else if (r.say) daySay(r.say);
}
setTimeout(() => dayLook(true), 1500);
setInterval(() => dayLook(false), 30000);

/* ------------------------------------------------------------ the page "My day", #/day */
async function dayPage(force) {
  const inAdd = !!document.activeElement?.closest?.('#dayadd');
  if ((inAdd || document.activeElement?.id === 'dayweekadd') && !force) return;   /* typing: the next look draws it */
  const d = await api('/day');
  const at = $('#main');
  const keep = $('#dayadd') ? dayLines($('#dayadd')) : [], keepWeek = $('#dayweekadd')?.value || '';
  const tasks = new Set(d.unfinished.map((u) => u.task));
  const carried = d.carried.filter((c) => !c.task || !tasks.has(c.task));
  const row = (u, i, kind, about) => `<li class="dayrow"><span class="stack" style="gap:2px"><span>${esc(u.line)}</span><span class="mu small">${about}${u.twins?.length ? ` · ${dayTwins(u)}` : ''}</span></span>
      <span class="inline">${u.twins?.length ? `<button class="outline" data-merge="${kind}${i}" title="Make them one task: their notes brought together">Merge</button>` : ''}<button class="outline" data-keep="${kind}${i}">Today</button>${kind === 'u' ? `<button class="outline" data-postpone="${i}">Postpone</button>` : ''}${u.task ? `<button data-drop="${kind}${i}">Delete</button>` : ''}</span></li>`;
  at.innerHTML = `<div class="page gap daypage">
    <header class="stack" style="gap:6px"><div class="mu cond">My day</div>
      <h1>${new Date(d.date + 'T12:00').toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}</h1>
      ${d.freestyle ? '<div class="dayfree"><b>Freestyle today.</b> <span class="mu">Nothing takes over your screen: no box, no take-over at :55, no evening review, no voice.</span> <button class="outline daychip" id="dayfreeundo">Undo</button></div>'
        : ''}
      <div class="inline">${d.freestyle ? '' : '<button class="outline daychip" id="dayfreego" title="Nothing takes over your screen today: no box, no take-over at :55, no evening review, no voice">Freestyle today</button>'}<button class="outline daychip" id="daystatsgo">Stats</button></div></header>
    <section class="stack">${dayGoals(d, false)}${dayWaiting(d, false)}
      ${d.week.left.length ? `<div class="mu small">Left open last week: ${d.week.left.map((t, i) => `<button class="outline daychip" data-weekkeep="${i}" title="Keep it as a goal of this week">+ ${esc(t)}</button>`).join(' ')}</div>` : ''}
      <div class="inline"><input class="field" id="dayweekadd" placeholder="${d.week.goals.length ? 'Another goal for this week' : 'A goal for this week: your todos group under it'}" aria-label="A goal for this week"><button class="outline" id="dayweekgo">Add to the week</button></div></section>
    ${dayBefore(d).length ? `<section class="stack"><h2>From previous days</h2><div class="mu small">Still open, in every workspace: one click puts it on today. A task can also be postponed, or deleted from your days (it stays in its backlog, with no date).</div><ul class="daygoals">${carried.map((u, i) => row(u, i, 'c', u.nudge ? 'it has waited a while' : `from ${esc(u.from)}`)).join('')}${d.unfinished.map((u, i) => row(u, i, 'u', `due ${esc(u.from)}${u.times ? ' · ' + dayTimes(u.times) : ''}`)).join('')}</ul></section>` : ''}
    <section class="stack"><h2>Add todos</h2>${dayInput('dayadd')}<div class="inline"><button class="outline" id="dayaddgo">Add</button></div></section>
    ${d.goals.length ? `<section class="stack"><h2>Wrap my day</h2>${d.review ? `<div>${esc(d.review.text || 'No words.')}</div><div class="mu small">${esc(d.review.at.slice(11, 16))} · ${d.review.carry.length} back on your next day, ${(d.review.postpone || []).length} postponed, ${d.review.drop.length} abandoned</div>` : '<div class="mu">Not wrapped yet: the take-over still comes at :55.</div>'}<div class="inline"><button class="outline" id="dayreviewopen">${d.review ? 'Review again' : 'Wrap my day'}</button></div></section>` : ''}
    ${d.checkins.length ? `<section class="stack"><h2>Check-ins</h2><ul class="daychecks">${d.checkins.slice().reverse().map((c) => `<li><span class="mu num">${esc(c.at.slice(11, 16))}</span><span>${esc(c.text || (c.done.length ? 'ticked ' + c.done.length : '—'))}${c.seen.length ? `<span class="mu small"> · ${c.seen.map(esc).join(' · ')}</span>` : ''}</span></li>`).join('')}</ul></section>` : ''}
    ${d.postponed.length ? `<section class="stack daypostponed"><h2>Postponed <span class="daycount num">${d.postponed.length}</span></h2><div class="mu small">What you put off, the most postponed first. It waits here until you put it back on today or delete it.</div><ul class="daygoals">${d.postponed.map((u, i) => row(u, i, 'p', `<span class="daycount num">${dayTimes(u.times)}</span>`)).join('')}</ul></section>` : ''}
  </div>`;
  const add = $('#dayadd');
  dayFill(add, keep);
  $('#dayweekadd').value = keepWeek;
  add.save = async (line) => { await api('/day/goals', 'POST', { lines: [line] }); await dayPage(true); };
  add.send = () => $('#dayaddgo').click();
  if (inAdd) dayEnd(dayFields(add).pop());   /* a line saved with Enter: the next one is written at once */
  const of = (key) => ({ u: d.unfinished, p: d.postponed, c: carried })[key[0]][key.slice(1)];
  const act = (path, method, body) => guard(async () => { await api(path, method, body); dayPage(); });
  at.querySelectorAll('[data-goal]').forEach((b) => { b.onchange = () => act(`/day/goals/${b.dataset.goal}`, 'POST', { done: b.checked, on: b.dataset.on || '' }); });
  at.querySelectorAll('[data-kindof]').forEach((b) => { b.onclick = () => act(`/day/goals/${b.dataset.kindof}/kind`, 'POST', { kind: b.dataset.kind, on: b.dataset.on || '' }); });
  if ($('#dayfreego')) $('#dayfreego').onclick = () => act('/day/freestyle', 'POST', { on: true });
  if ($('#dayfreeundo')) $('#dayfreeundo').onclick = () => act('/day/freestyle', 'POST', { on: false });
  $('#daystatsgo').onclick = dayStatsOpen;
  at.querySelectorAll('[data-week]').forEach((b) => { b.onchange = () => act(`/day/week/${b.dataset.week}`, 'POST', { done: b.checked }); });
  at.querySelectorAll('[data-weekdrop]').forEach((b) => { b.onclick = () => act(`/day/week/${b.dataset.weekdrop}`, 'DELETE'); });
  at.querySelectorAll('[data-weekkeep]').forEach((b) => { b.onclick = () => act('/day/week', 'POST', { lines: [d.week.left[b.dataset.weekkeep]] }); });
  at.querySelectorAll('[data-weekadd]').forEach((b) => {   /* a field that names the goal, ready to be written */
    b.onmousedown = (e) => e.preventDefault();
    b.onclick = () => dayRef(add, b.dataset.weekadd);
  });
  const each = (u, path) => guard(async () => { for (const task of dayAll(u)) await api(path, 'POST', { workspace: u.workspace, task }); dayPage(); });
  at.querySelectorAll('[data-merge]').forEach((b) => { b.onclick = () => guard(async () => { await dayMerge(of(b.dataset.merge)); dayPage(); }); });
  at.querySelectorAll('[data-keep]').forEach((b) => { b.onclick = () => guard(async () => { const u = of(b.dataset.keep); await dayMerge(u); await api('/day/goals', 'POST', { lines: [u.line] }); dayPage(); }); });
  at.querySelectorAll('[data-postpone]').forEach((b) => { b.onclick = () => each(d.unfinished[b.dataset.postpone], '/day/postpone'); });
  at.querySelectorAll('[data-drop]').forEach((b) => { b.onclick = () => each(of(b.dataset.drop), '/day/drop'); });
  at.querySelectorAll('[data-ws]').forEach((a) => { a.onclick = (e) => { if (window.opener || window.swimDesktop) return; e.preventDefault(); go(a.getAttribute('href')); }; });
  if ($('#dayreviewopen')) $('#dayreviewopen').onclick = () => dayEvening(false);
  const addWeek = () => guard(async () => {
    const text = $('#dayweekadd').value.trim();
    if (!text) return $('#dayweekadd').focus();
    await api('/day/week', 'POST', { lines: [text] });
    $('#dayweekadd').value = '';
    $('#dayweekadd').blur();
    dayPage();
  });
  $('#dayweekgo').onclick = addWeek;
  $('#dayweekadd').onkeydown = (e) => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); addWeek(); } };
  $('#dayaddgo').onclick = () => guard(async () => {
    const lines = dayLines(add);
    if (!lines.length) return dayFields(add)[0].focus();
    await api('/day/goals', 'POST', { lines });
    dayFill(add);
    document.activeElement?.blur();
    dayPage(true);
  });
}

/* ------------------------------------------------------------ how the days went: a modal, opened by Stats only */
/* Rates and averages over 30 days and this week, the 30-day strip, and what served each goal of the week. No streak. */
const DAY_STATES = { complete: 'every goal done', partial: 'some goals left open', missed: 'no goals on a working day', free: 'freestyle', off: 'day off', none: 'before your first day' };
function dayStatsBody(st) {
  const n = (x, unit = '') => (x == null ? '—' : x + unit);
  const sq = (x) => `<i class="ds-${x.state}${x.today ? ' ds-today' : ''}" style="--s:${x.score ?? 1}" title="${esc(x.date)}: ${DAY_STATES[x.state]}${x.set ? ` · ${x.done}/${x.set} done` : ''}${x.turns ? ` · ${x.turns} agent turns` : ''}"></i>`;
  const rows = [['Days complete', (t) => `${t.complete}/${t.set}`], ['Goals done', (t) => n(t.score, '%')], ['Goals done a day', (t) => n(t.done_per_day)],
    ['Threads a goal', (t) => n(t.threads_per_goal)], ['Agent turns a goal', (t) => n(t.turns_per_goal)], ['Freestyle days', (t) => t.free], ['Working days without goals', (t) => t.missed]];
  const weeks = (st.weeks || []).map((w) => `<div class="stack" style="gap:4px"><div class="mu cond">${esc(w.week)}</div><ul class="daystatweek">${w.goals.map((g) => `<li class="${g.done ? 'done' : ''}"><span>${dayMarks(g.text)}</span><span class="num ${g.set ? '' : 'mu'}">${g.set ? `${g.finished}/${g.set} todos done` : 'no todo'}</span></li>`).join('')}${w.other.set ? `<li><span class="mu">Under no goal of the week</span><span class="num">${w.other.finished}/${w.other.set}</span></li>` : ''}</ul></div>`).join('');
  return `<table class="daystattable"><thead><tr><th></th><th>This week</th><th>30 days</th></tr></thead><tbody>${rows.map(([label, f]) => `<tr><td>${label}</td><td class="num">${f(st.week)}</td><td class="num">${f(st.month)}</td></tr>`).join('')}</tbody></table>
    <div class="daystrip" role="img" aria-label="The last 30 days">${st.days.map(sq).join('')}</div>
    <div class="mu small">A square a day: full when every goal was done, lighter when some were, grey without goals, dashed when freestyle, empty on a day off.</div>
    ${weeks ? `<div class="stack" style="gap:10px"><h3>What served the week's goals</h3>${weeks}</div>` : ''}`;
}
async function dayStatsOpen() {
  const st = await api('/day/stats').catch(() => null);
  if (!st) return;
  const box = overlay('daystats');
  box.innerHTML = `<div class="mailsheet daysheet" role="dialog" aria-modal="true" aria-labelledby="daystatstitle"><h2 id="daystatstitle">How your days went</h2>${dayStatsBody(st)}<div class="inline"><button class="pill" id="daystatsclose">Close</button></div></div>`;
  const close = () => box.remove();
  $('#daystatsclose').onclick = close;
  $('#daystatsclose').focus();
  box.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(); } });
}

/* ------------------------------------------------------------ its settings: a group of the Guardian tab, in Settings */
function dayPrefs(w) {
  const a = { goals: false, days: [0, 1, 2, 3, 4], again: 10, hourly: false, hold: 10, voice: false, drift: 20, words: '', evening: '18:00', ...(w.accountability || {}) };
  const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d, i) => `<label class="gday"><input type="checkbox" data-aday value="${i}" ${a.days.includes(i) ? 'checked' : ''}>${d}</label>`).join('');
  const num = (id, v, min, max, label, unit) => `<span class="inline" style="overflow:visible;flex-grow:3"><input class="field" id="${id}" type="number" min="${min}" max="${max}" step="1" aria-label="${label}" value="${v}" style="flex:0 0 110px"><span class="mu">${unit}</span></span>`;
  return `<section class="stack" id="aprefs"><h2>Intentionality and accountability</h2><div>
      <label class="line check"><input class="fix" type="checkbox" id="agoals" ${a.goals ? 'checked' : ''}><span class="on">Goals of the day</span><span class="mu" style="flex-grow:3">The first time you open Swim, a full screen asks what you will get done today</span></label>
      <div class="line"><span class="on">On</span><span class="gdays" style="overflow:visible;flex-grow:3">${days}</span></div>
      <div class="line"><span class="on">Skipped, back after</span>${num('aagain', a.again, 1, 240, 'Minutes before the box comes back', 'minutes, until a goal is written')}</div>
      <label class="line check"><input class="fix" type="checkbox" id="ahourly" ${a.hourly ? 'checked' : ''}><span class="on">At :55 each hour</span><span class="mu" style="flex-grow:3">While you use Swim, it takes the screen at :55: your list, and where you stand. Not once you wrapped your day</span></label>
      <div class="line"><span class="on">Cannot be closed for</span>${num('ahold', a.hold, 0, 120, 'Seconds it cannot be closed', 'seconds')}</div>
      <label class="line check"><input class="fix" type="checkbox" id="avoice" ${a.voice ? 'checked' : ''}><span class="on">The guardian speaks</span><span class="mu" style="flex-grow:3">Out loud, when the list does not move or your time goes elsewhere. Once an hour at most, never in a meeting</span></label>
      <div class="line"><span class="on">Elsewhere for more than</span>${num('adrift', a.drift, 1, 100, 'Percent of the day elsewhere', '% of the day, on workspaces none of your goals is for')}</div>
      <div class="line"><span class="on">Evening review from</span><span class="inline" style="overflow:visible;flex-grow:3"><input class="field" id="aevening" type="time" aria-label="Time of the evening review" value="${esc(a.evening)}" style="flex:0 0 140px"><span class="mu">your day read back, and what goes on to the next one. Empty for none</span></span></div>
      <div class="line"><span class="on">How to speak to you</span><span style="overflow:visible;flex-grow:3"><textarea class="field" id="awords" rows="3" aria-label="How the guardian speaks to you" placeholder="Your words for it: the tone, the language, what moves you. Used in everything it says.">${esc(a.words)}</textarea></span></div></div>
      <div class="note">For every workspace. Your goals are kept in Zero, as your day: <a href="#/day">My day</a> shows them on their own, to keep beside your work. Zero's Main reads them and your answers at :55.</div></section>`;
}
function dayPrefsBind(save) {
  const read = () => ({
    goals: $('#agoals').checked, days: [...document.querySelectorAll('[data-aday]:checked')].map((x) => +x.value),
    again: +$('#aagain').value || 10, hourly: $('#ahourly').checked, hold: +$('#ahold').value, voice: $('#avoice').checked,
    drift: +$('#adrift').value || 20, words: $('#awords').value.trim(), evening: $('#aevening').value,
  });
  for (const el of document.querySelectorAll('#aprefs input, #aprefs textarea')) el.onchange = () => save({ accountability: read() });
}
