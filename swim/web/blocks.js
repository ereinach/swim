/* Blocks: what a reply asks of the owner, answered with a click rather than typed (blocks.py).
   - questions: one at a time, a carousel; the answers go back together as one message.
   - tradeoff: options side by side, each with the problems it comes with first, then pros and cons.
   - confirm: an action that leaves the computer or cannot be undone, with Go ahead and Don't.
   - approve: the plan, with Approve and Change it, before the work starts.
   - checks: what the agent ran to check its work, passed or failed, with Fix it.
   - habit: a habit an agent proposes, or a change to one, with Add to habits and Dismiss. It shows what clashes
     with the other habits and the principles (found by Swim; the principles are read in the background, so the
     card fills in when they have been). Stays usable until answered, like later.
   - later: what came up but is not for now, each with Add to backlog, or Amend for one that repeats or adds to a
     task already there (named by the agent, or found by Swim); what it goes against shows as a warning. Stays usable after the turn:
     setting something aside does not expire. The task links back to the thread (its origin).
   - actions: changes to apply one click each (actions.js draws them).
   - changed: the files the turn changed (Swim's, not the agent's), each opening its diff.
   - replan: the plan steps Swim ticked after reading the reply (replan.js), each with its quote and an Undo.
   - limit: the session limit was hit; the thread carries on by itself when it resets, unless unticked.
     In the desktop app the computer can be kept awake until then (desktop/main.js).
   - failed: the turn stopped on an error, with Retry; one that passes is retried by itself.
   - setup: a specialist set itself up from its brief (hire.py): its events on the calendar and the habits of
     its threads, as they stand now (fetched, then kept); the habits it proposes are their own cards below.
   - context: the conversation is long enough that answers lose track; carry on in a fresh sub-thread.
   A block is live on the thread's last message while the agent is not working; after that it shows
   what was answered. Loaded before core.js, whose helpers ($, esc, api, md, guard, S) it uses. */
'use strict';

const bkey = (t, m) => `${t.id}:${m.id}`;
const live = (t, i) => i === t.messages.length - 1 && !t.running;

function blockCard(t, m, i) {
  return (m.setup ? setupCard(t, m) : '') + (m.checks ? checksCard(t, m, i) : '') + (m.changed ? changedCard(t, m) : '')
    + (m.questions ? decideCard(t, m, i, 'questions', () => questionsCard(t, m, i)) : '') + (m.tradeoff ? decideCard(t, m, i, 'tradeoff', () => tradeoffCard(t, m, i)) : '')
    + (m.approve ? decideCard(t, m, i, 'approve', () => approveCard(t, m, i)) : '') + (m.confirm ? decideCard(t, m, i, 'confirm', () => confirmCard(t, m, i)) : '') + (m.later ? laterCard(t, m) : '')
    + (m.actions ? actionsCard(t, m) : '') + (m.replan ? replanCard(t, m) : '') + (m.experiment && typeof experimentProposal === 'function' ? experimentProposal(t, m, i) : '')
    + (m.emails ? m.emails.map((e, k) => emailCard(t, m, e, k)).join('') : '')
    + (m.events ? m.events.map((e, k) => eventCard(t, m, e, k)).join('') : '') + (m.contacts ? m.contacts.map((c, k) => contactCard(t, m, c, k)).join('') : '')
    + (m.compare ? decideCard(t, m, i, 'compare', () => compareCard(t, m, i)) : '') + (m.revise ? decideCard(t, m, i, 'revise', () => reviseCard(t, m, i)) : '')
    + (m.products ? shopCard(t, m, i) : '')
    + (m.connect ? connectCard(t, m, i) : '') + (m.reports ? m.reports.map((r, k) => reportCard(t, m, r, k)).join('') : '')
    + (m.contribute ? contributeCard(t, m, m.contribute[0]) : '')
    + (m.surfaces ? m.surfaces.map((s, k) => decideCard(t, m, i, String(k), () => surfaceCard(t, m, s, k, i))).join('') : '')
    + (m.habits ? m.habits.map((h, k) => habitCard(t, m, h, k)).join('') : '');
}
/* the owner's message that answered a block, if they have answered */
const reply = (t, i) => t.messages.slice(i + 1).find((x) => x.role === 'user');

/* -------------------------------------------------------------- confirm */
const GO = 'Go ahead: ', NOGO = 'Don\'t: ';
function confirmCard(t, m, i) {
  const c = m.confirm, on = live(t, i), r = !on && reply(t, i);
  const said = r && (r.text.startsWith(GO) ? 'You said go ahead.' : r.text.startsWith(NOGO) ? 'You said don\'t.' : 'You answered below.');
  return `<div class="block confirm ${on ? '' : 'asked'}" role="group" aria-label="${esc(m.who)} asks before acting" data-block="${esc(bkey(t, m))}">
    <div class="lab">${esc(m.who)} asks before</div><div class="q">${esc(c.action)}</div>
    ${c.details ? `<div class="details">${md(c.details)}</div>` : ''}
    ${on ? `<div class="inline"><button type="button" class="pill yes" data-confirm="go">Go ahead</button><button type="button" class="pill" data-confirm="no">Don't</button></div>`
      : `<div class="mu">${said || 'Not answered.'}</div>`}</div>`;
}

/* -------------------------------------------------------------- approve */
const APPROVED = 'Plan approved. Go ahead.';
function approveCard(t, m, i) {
  const a = m.approve, on = live(t, i), r = !on && reply(t, i);
  return `<div class="block approve ${on ? '' : 'asked'}" role="group" aria-label="A plan to approve" data-block="${esc(bkey(t, m))}">
    <div class="lab">Plan to approve</div>${a.summary ? `<div class="q">${esc(a.summary)}</div>` : ''}
    ${(a.steps || []).length ? `<ol>${a.steps.map((x) => `<li>${esc(x)}</li>`).join('')}</ol>` : ''}
    ${on ? `<div class="inline"><button type="button" class="pill yes" data-approveplan>Approve</button><button type="button" class="pill" data-changeplan>Change it</button></div>`
      : `<div class="mu">${r ? (r.text === APPROVED ? 'Approved.' : 'You answered below.') : 'Not answered.'}</div>`}</div>`;
}

/* ---------------------------------------------------------------- habit */
const HABIT_WARN = { principle: 'Against your principles', habit: 'Against another habit', risk: 'Runs without asking', cost: 'Fires often', agent: 'No such agent' };
const HABIT_DO = { run: 'Run', remind: 'Remind the agent', ask: 'Ask the agent', tell: 'Alert you' };
function habitCard(t, m, h, k) {
  const away = h.state === 'dismissed', done = h.state === 'added' || h.state === 'updated';
  const clash = h.warnings.some((w) => w.source === 'principle' || w.source === 'habit');
  const scope = h.everywhere ? 'In every workspace' : h.agent ? `Only for ${h.agent}'s threads` : 'In this workspace';
  const mine = `data-hm="${m.id}" data-hk="${k}"`;
  const state = away ? '<div class="mu">Dismissed.</div>'
    : done ? `<div class="mu">${h.state === 'updated' ? 'Habit updated' : 'Added to habits'}, and on. <a href="#/w/${esc(h.home)}/admin">See it in Preferences</a>.</div>`
    : `<div class="inline">${h.problems.length ? '' : `<button type="button" class="pill yes" data-habit="add" ${mine}>${h.id ? 'Update' : 'Add'}${clash ? ' anyway' : h.id ? ' habit' : ' to habits'}</button>`}
        <button type="button" class="pill" data-habit="dismiss" ${mine}>Dismiss</button></div>`;
  const check = h.problems.length || done || away ? ''
    : h.check === 'pending' ? '<div class="mu">Reading it against your principles and habits…</div>'
    : h.check === 'unavailable' ? '<div class="mu">Could not read it against your principles just now.</div>'
    : h.warnings.length ? '' : '<div class="ok">Nothing in your principles or other habits goes against it.</div>';
  return `<div class="block habit ${away || done ? 'asked' : ''}" role="group" aria-label="A habit to add" data-block="${esc(bkey(t, m))}">
    <div class="lab">${h.id ? 'Change to a habit' : 'New habit'}</div><div class="q">${esc(h.title)}</div>
    <div class="rule">When ${esc(h.when_text || h.when || '…')}${h.match ? ` and it matches <code>${esc(h.match)}</code>` : ''}: ${esc(HABIT_DO[h.do] || h.do || '…')} <code>${esc(h.what || '')}</code></div>
    <div class="mu">${scope}${h.off && !done && !away ? '. It is off now; adding turns it on' : ''}</div>
    ${h.note ? `<div class="note">${esc(h.note)}</div>` : ''}
    ${h.diff.length ? `<ul class="was">${h.diff.map((d) => `<li><span class="mu">${esc(d.field)}</span> <del>${esc(d.was)}</del> → <b>${esc(d.now)}</b></li>`).join('')}</ul>` : ''}
    ${h.problems.length ? `<ul>${h.problems.map((x) => `<li class="w"><b>Cannot be added</b> ${esc(x)}</li>`).join('')}</ul>` : ''}
    ${h.warnings.length && !away ? `<ul>${h.warnings.map((w) => `<li class="w ${esc(w.source)}"><b>${esc(HABIT_WARN[w.source] || 'Careful')}</b> ${esc(w.text)}</li>`).join('')}</ul>` : ''}
    ${check}${state}</div>`;
}

/* ---------------------------------------------------------------- later */
/* Discuss: the item's words go into the message box as a quoted line, under what is already there, so that
   several can be discussed in one message. The box's own `input` listener grows it and keeps the draft. */
document.addEventListener('click', (e) => {
  const x = e.target.closest('[data-discuss]'), el = $('#say');
  if (!x || !el) return;
  const had = el.value.replace(/\s+$/, '');
  el.value = (had ? had + '\n' : '') + '> ' + x.dataset.discuss + '\n';
  el.dispatchEvent(new Event('input'));
  el.focus(); el.setSelectionRange(el.value.length, el.value.length);
  el.scrollTop = el.scrollHeight;
});
function laterCard(t, m) {
  /* each item adds a task, or amends one already in the backlog: the one it names, or one it looks like (backlog.py) */
  const free = (x) => !x.task && !x.ignored && !(x.similar || []).length;
  const left = m.later.filter(free).length;
  const tl = (r) => `<a href="${base()}/tasks/${esc(r.id)}">${esc(r.title)}</a>`;
  const row = (x, k) => {
    const like = (x.similar || [])[0];
    const act = x.task ? `<a class="cond" href="${base()}/tasks/${esc(x.task)}">${x.amended ? 'Amended' : 'In the backlog'}</a>`
      : x.amend ? `<button type="button" class="pill" data-later="${k}" data-ldo="amend">Amend</button>`
      : like ? `<span class="inline" style="gap:6px"><button type="button" class="pill" data-later="${k}" data-ldo="amend" data-into="${esc(like.id)}">Amend it</button><button type="button" class="pill" data-later="${k}" data-ldo="add">Add anyway</button></span>`
      : `<button type="button" class="pill" data-later="${k}">Add to backlog</button>`;
    const said = x.task ? '' : x.amend ? `<div class="mu">Amends ${tl(x.amend)}</div>`
      : like ? `<div class="mu">Looks like ${tl(like)}, already in the backlog</div>` : '';
    const warn = x.task ? '' : (x.warnings || []).map((w) => `<div class="warn">${esc(w)}</div>`).join('')
      + (x.check === 'pending' ? '<div class="mu">Comparing with the backlog…</div>' : '');
    const now = x.now ? '<span class="cond">Asked now</span>' : `<button type="button" class="pill" data-later="${k}" data-ldo="now">Do now</button>`;
    const skip = `<button type="button" class="pill" data-later="${k}" data-ldo="ignore" title="Leave it out: it is not added to the backlog">Ignore</button>`;
    const talk = `<button type="button" class="pill" data-discuss="${esc(x.title + (x.note ? ': ' + x.note : ''))}" title="Put it in the message box, to talk about it">Discuss</button>`;
    if (x.ignored) return `<li><span><b>${esc(x.title)}</b>${x.note ? `<span class="mu"> ${esc(x.note)}</span>` : ''}</span><span class="act"><span class="cond">Ignored</span></span></li>`;
    return `<li><span><b>${esc(x.title)}</b>${x.note ? `<span class="mu"> ${esc(x.note)}</span>` : ''}${said}${warn}</span><span class="act">${act}${now}${talk}${x.task ? '' : skip}</span></li>`;
  };
  return `<div class="block later" role="group" aria-label="For later" data-block="${esc(bkey(t, m))}">
    <div class="lab">For later</div>
    <ul>${m.later.map(row).join('')}</ul>
    ${left > 1 ? '<div class="inline end"><button type="button" class="pill yes" data-later="all">Add all to backlog</button></div>' : ''}</div>`;
}
/* --------------------------------------------------------------- checks */
function checksCard(t, m, i) {
  const bad = m.checks.filter((c) => !c.ok);
  return `<div class="block checks ${bad.length ? 'bad' : 'good'}" role="group" aria-label="Checks" data-block="${esc(bkey(t, m))}">
    <div class="lab">${bad.length ? `${bad.length} of ${m.checks.length} check${m.checks.length === 1 ? '' : 's'} failed` : `${m.checks.length === 1 ? 'Check' : 'All ' + m.checks.length + ' checks'} passed`}</div>
    <ul>${m.checks.map((c) => `<li class="${c.ok ? 'ok' : 'no'}"><span class="mk">${c.ok ? '✓' : '✕'}</span><code>${esc(c.name)}</code>${c.detail ? `<span class="mu"> ${esc(c.detail)}</span>` : ''}</li>`).join('')}</ul>
    ${bad.length && live(t, i) ? '<div class="inline"><button type="button" class="pill yes" data-fixchecks>Fix it</button></div>' : ''}</div>`;
}

/* -------------------------------------------------------------- setup */
const CLOCKS = {};   /* agent id -> its calendar and habits, once fetched for a card */
function setupCard(t, m) {
  const aid = m.setup, c = CLOCKS[aid];
  if (!c) guard(async () => {
    CLOCKS[aid] = await api(`/ws/${S.route.wid}/agents/${encodeURIComponent(aid)}/clock`).catch(() => ({ events: [], habits: [], gone: true }));
    document.querySelectorAll(`[data-clock="${CSS.escape(aid)}"]`).forEach((el) => { el.outerHTML = setupCard(t, m); });
  });
  return `<div class="block setup" data-clock="${esc(aid)}"><div class="q">${esc(m.who)} is set up</div>
    ${!c ? '<div class="mu">Reading its calendar…</div>' : c.gone ? '<div class="mu">This agent was removed.</div>' : clockHTML(c, aid)}
    <div class="inline"><a href="${base()}/agents/${esc(aid)}">Its page</a></div></div>`;
}

/* -------------------------------------------------------------- changed */
const DIFFS = {};   /* "from:to:path" -> its diff, once fetched */
function changedCard(t, m) {
  const c = m.changed, n = c.files.length + (c.more || 0);
  const num = (v, sign) => (v === null ? '' : `<span class="${sign === '+' ? 'add' : 'del'}">${sign}${v}</span>`);
  const add = c.files.reduce((a, f) => a + (f.add || 0), 0), del = c.files.reduce((a, f) => a + (f.del || 0), 0);
  return `<details class="block changed"><summary><span>${n} file${n === 1 ? '' : 's'} changed</span>${num(add, '+')}${num(del, '-')}</summary>
    <ul>${c.files.map((f) => { const k = `${c.from}:${c.to}:${f.path}`; return `<li><details data-diff="${esc(k)}" ${DIFFS[k] ? 'open' : ''}><summary><code>${esc(f.path)}</code>${f.add === null ? '<span class="mu">binary</span>' : num(f.add, '+') + num(f.del, '-')}</summary>${DIFFS[k] ? diffHTML(DIFFS[k]) : ''}</details></li>`; }).join('')}
    ${c.more ? `<li class="mu">and ${c.more} more</li>` : ''}</ul></details>`;
}
function diffHTML(text) {
  const rows = text.split('\n').filter((l) => !/^(diff --git|index |--- |\+\+\+ )/.test(l));
  return `<pre class="diff">${rows.map((l) => `<span class="${l[0] === '+' ? 'add' : l[0] === '-' ? 'del' : l.startsWith('@@') ? 'hunk' : ''}">${esc(l) || ' '}</span>`).join('\n')}</pre>`;
}
document.addEventListener('toggle', (e) => {
  const d = e.target;
  if (!d.matches || !d.matches('details[data-diff]') || !d.open || DIFFS[d.dataset.diff]) return;
  const [since, to, ...rest] = d.dataset.diff.split(':'), path = rest.join(':');
  guard(async () => {
    const r = await api(`${bpath()}/diff?since=${since}&to=${to}&path=${encodeURIComponent(path)}`);
    DIFFS[d.dataset.diff] = r.diff || '(no change)';
    d.insertAdjacentHTML('beforeend', diffHTML(DIFFS[d.dataset.diff]));
  });
}, true);

/* --------------------------------------------------------------- failed */
function failedCard(t) {
  const f = t.failed;
  if (!f || t.running) return '';
  const left = f.next ? Math.max(0, Math.ceil((f.next * 1000 - Date.now()) / 60000)) : 0;
  const state = f.auto ? (left ? `Trying again by itself in ${left} min (try ${f.tries} of 3).` : 'Trying again in a moment.')
    : f.stopped ? 'You stopped it.' : f.tries > 1 ? `It failed ${f.tries} times.` : '';
  return `<div class="block failed" role="group" aria-label="The turn stopped">
    <div class="on">${f.stopped ? 'The turn was stopped.' : 'The turn stopped on an error.'} ${esc(state)}</div>
    <div class="inline"><button type="button" class="pill yes" data-retry>${f.stopped ? 'Carry on' : 'Retry now'}</button></div></div>`;
}

/* -------------------------------------------------------------- stalled */
/* The agent carried on by itself (swim/onward.py) and stopped short of its plan: said as such, never as done. */
const CARRY_ON = 'Carry on with the plan.';
function stalledCard(t) {
  const s = t.onward && t.onward.stalled, last = t.messages[t.messages.length - 1];
  if (!s || t.running || !last || last.role !== 'agent') return '';
  return `<div class="block failed" role="group" aria-label="The agent stalled">
    <div class="on">${esc(s)}</div>
    <div class="inline"><button type="button" class="pill yes" data-carryon>Carry on</button></div>
    <div class="note">It waits for you here: read its last reply, then send it on, or tell it what to do instead.</div></div>`;
}

/* -------------------------------------------------------------- context */
function contextCard(t) {
  const c = ctxOf(t.context), last = t.messages[t.messages.length - 1];
  if (!c || !c.warn || t.running || !last || last.role !== 'agent' || localStorage.getItem('ctxok:' + t.id) === String(last.id)) return '';
  return `<div class="block context" role="group" aria-label="Context almost full">
    <div class="on">This conversation fills ${c.pct}% of the context. Answers start to lose track of earlier details.</div>
    <div class="inline"><button type="button" class="pill yes" data-compact>Compact this conversation</button><button type="button" class="pill" data-fresh>Carry on in a fresh thread</button><button type="button" class="pill" data-ctxok="${last.id}">Not now</button></div>
    <div class="note">Compacting keeps this thread: older messages become a summary the agent carries on from. A fresh thread starts from this thread's branch, with its last reply and its plan, and merges back into it.</div></div>`;
}

/* ------------------------------------------------------------ questions */
/* Drawn as an A2UI surface while they wait for an answer (`SURFACE_OF.questions` in a2ui.js). A question about words
   someone said (a call's transcript, calls.js) shows the sentence they stand in above it. */
function questionsCard(t, m, i) {
  const qs = m.questions;
  if (!live(t, i)) {
    return `<div class="block asked" data-block="${esc(bkey(t, m))}"><div class="mu">${qs.length === 1 ? 'A question' : qs.length + ' questions'}, answered below</div>
      <ol>${qs.map((q) => `<li>${esc(q.q)}</li>`).join('')}</ol></div>`;
  }
  return surfaceSlot(t, m, 'questions', i, { cls: 'questions', before: qs.map((q) => (callWord(t, q) || {}).html || '').join('') });
}

/* ------------------------------------------------------------- tradeoff */
function tradeoffCard(t, m, i) {
  const d = m.tradeoff, on = live(t, i);
  const next = !on && t.messages.slice(i + 1).find((x) => x.role === 'user');
  const chosen = next && d.options.find((o) => next.text.startsWith(`I choose **${o.name}**`));
  const list = (cls, title, items) => items.length ? `<div class="${cls}"><div class="lab">${title}</div><ul>${items.map((x) => `<li>${esc(x)}</li>`).join('')}</ul></div>` : '';
  return `<div class="block tradeoff ${on ? '' : 'asked'}" role="group" aria-label="A decision" data-block="${esc(bkey(t, m))}">
    ${d.question ? `<div class="q">${esc(d.question)}</div>` : ''}
    <div class="sides">${d.options.map((o, k) => `<div class="side ${o.recommended ? 'recd' : ''} ${chosen === o ? 'chosen' : ''}">
      <div class="name"><b>${esc(o.name)}</b>${o.recommended ? '<small class="rec">Recommended</small>' : ''}${chosen === o ? '<small class="rec">Chosen</small>' : ''}</div>
      ${list('live', 'What we live with', o.problems)}${list('pros', 'For', o.pros)}${list('cons', 'Against', o.cons)}
      ${on ? `<button type="button" class="pill yes" data-tchoose="${k}">Choose this</button>` : ''}</div>`).join('')}</div>
    ${on ? '<div class="note">None of them? Say why in the message box.</div>' : ''}</div>`;
}

/* ---------------------------------------------------------------- limit */
function limitCard(t) {
  const l = t.limit;
  if (!l || t.running) return '';
  const at = l.resets ? new Date(l.resets * 1000) : null, left = at ? at - Date.now() : 0;
  const clock = at && at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  const mins = Math.ceil(left / 60000), wait = mins > 90 ? `${Math.round(mins / 60)} h` : `${mins} min`;
  const state = !at ? 'Claude Code did not say when it resets.'
    : left > 0 ? `It resets at ${clock}, in ${wait}.`
    : l.resume ? 'It has reset: carrying on in a moment.' : 'It has reset.';
  const desk = window.swimDesktop && window.swimDesktop.awake;
  return `<div class="block limit" role="group" aria-label="Session limit">
    <div class="on">Session limit reached. ${esc(state)}</div>
    ${at ? `<label class="check"><input type="checkbox" data-limit="resume" ${l.resume ? 'checked' : ''}> Keep going when it resets</label>` : ''}
    ${at && desk ? `<label class="check"><input type="checkbox" data-limit="awake" ${l.awake ? 'checked' : ''} ${l.resume ? '' : 'disabled'}> Keep this computer awake until then</label>` : ''}
    <div class="inline"><button type="button" class="pill" data-limitnow>${at && left > 0 ? 'Try now' : 'Carry on'}</button></div>
    ${at && !desk ? '<div class="note">Swim carries on only while this computer is awake. The desktop app can keep it awake.</div>' : ''}</div>`;
}

/* ------------------------------------------------------------- answers */
const bpath = () => `/ws/${S.route.wid}/threads/${S.route.arg}`;
const owner = (el) => { const b = el.closest('[data-block]'); return b && { key: b.dataset.block, m: S.thread.messages.find((m) => `${S.thread.id}:${m.id}` === b.dataset.block) }; };
/* An answer to a decision card waits while its reply has another one open, and the last sends them all (held.js).
   Any other answer (Fix it) takes along what is held. */
async function answer(text, el) {
  el.closest('.block').querySelectorAll('button, input').forEach((x) => { x.disabled = true; });
  const t = S.thread, m = heldReply(t), slot = heldSlot(el), b = el.closest('[data-block]');
  if (m && slot && b && b.dataset.block === bkey(t, m)) {
    const held = { ...heldGet(t, m), [slot]: text };
    heldPut(t, m, held);
    if (heldOpen(m, held).length) { S.last = ''; return thread(false); }
    text = heldJoin(m, held);
  } else text = heldWith(t, text);
  try { await api(bpath() + '/messages', 'POST', { text }); heldClear(t); } finally { S.last = ''; await thread(false); }
}

document.addEventListener('click', (e) => {
  const x = e.target.closest('[data-habit], [data-later], [data-tchoose], [data-limitnow], [data-carryon], [data-retry], [data-fresh], [data-compact], [data-ctxok], [data-confirm], [data-approveplan], [data-changeplan], [data-fixchecks]');
  if (!x || x.disabled) return;
  if (x.matches('[data-limitnow]')) return guard(async () => { x.disabled = true; await api(bpath() + '/limit/now', 'POST'); S.last = ''; await thread(false); });
  if (x.matches('[data-carryon]')) return guard(async () => { x.disabled = true; try { await api(bpath() + '/messages', 'POST', { text: CARRY_ON }); } finally { S.last = ''; await thread(false); } });
  if (x.matches('[data-retry]')) return guard(async () => { x.disabled = true; await api(bpath() + '/retry', 'POST'); S.last = ''; await thread(false); });
  if (x.matches('[data-compact]')) return guard(async () => { x.disabled = true; await api(bpath() + '/compact', 'POST', {}); S.last = ''; await thread(false); });
  if (x.matches('[data-fresh]')) return guard(async () => { x.disabled = true; const n = await api(bpath() + '/fresh', 'POST'); go(`#/w/${S.route.wid}/t/${n.id}`); });
  if (x.matches('[data-ctxok]')) { localStorage.setItem('ctxok:' + S.route.arg, x.dataset.ctxok); S.last = ''; return guard(() => thread(false)); }
  if (x.matches('[data-habit]')) return guard(async () => {
    x.closest('.block').querySelectorAll('button').forEach((b) => { b.disabled = true; });
    try { await api(bpath() + '/habit', 'POST', { message: +x.dataset.hm, item: +x.dataset.hk, do: x.dataset.habit }); }
    finally { Object.keys(CLOCKS).forEach((k) => delete CLOCKS[k]); S.last = ''; await thread(false); }   /* a setup card shows the habit now */
  });
  const o = owner(x);
  if (!o || !o.m) return;
  if (x.matches('[data-later]')) return guard(async () => {
    x.disabled = true;
    await api(bpath() + '/later', 'POST', { message: o.m.id, item: x.dataset.later === 'all' ? null : +x.dataset.later, do: x.dataset.ldo || '', into: x.dataset.into || '' });
    S.last = ''; await thread(false);
  });
  if (x.matches('[data-confirm]')) return guard(() => answer(x.dataset.confirm === 'go' ? `${GO}${o.m.confirm.action}.` : `${NOGO}${o.m.confirm.action}. Leave it undone.`, x));
  if (x.matches('[data-approveplan]')) return guard(() => answer(APPROVED, x));
  if (x.matches('[data-fixchecks]')) return guard(() => answer(`Fix what failed:\n${o.m.checks.filter((c) => !c.ok).map((c) => `- \`${c.name}\`${c.detail ? ': ' + c.detail : ''}`).join('\n')}`, x));
  if (x.matches('[data-changeplan]')) { if (typeof composerInsert === 'function') composerInsert('Change the plan: ', true); else { const el = $('#say'); el.value = 'Change the plan: '; grow(el); el.focus(); } return; }   /* the phone has its own box (mobile.js) */
  if (x.matches('[data-tchoose]')) {
    const c = o.m.tradeoff.options[+x.dataset.tchoose];
    return guard(() => answer(`I choose **${c.name}**${c.problems.length ? `, and I can live with: ${c.problems.join('; ')}` : ''}.`, x));
  }
});
document.addEventListener('change', (e) => {
  const c = e.target.closest('[data-limit]');
  if (!c) return;
  guard(async () => {
    await api(bpath() + '/limit', 'PATCH', { [c.dataset.limit]: c.checked });
    window.swimDesktop?.awake?.();
    S.last = ''; await thread(false);
  });
});
