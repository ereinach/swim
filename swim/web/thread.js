'use strict';

/* ---------------------------------------------------------------- following the end */
/* Whether the page follows the conversation's end as it grows: yes until the owner scrolls up, and again once they come
   back down to the end. A distance alone ("within 80 px of the end") held the owner there: a trackpad scrolls a few
   pixels at a time, and the next word of an agent at work took the page back down before it got past 80. Pure: given
   whether it followed, the last place and this one, it says whether it follows now. */
function followsEnd(was, before, top, client, height) {
  if (top + client >= height - 1) return true;   /* at the end, to the pixel (a page that shrank is put there too) */
  if (top < before - 0.5) return false;          /* scrolled up: what grows below no longer brings the page down */
  return was;
}
const FOLLOW = { on: true, top: 0 };
/* The thread page asks it before following its end; a page just opened follows it unless it opened scrolled up (app.js). */
const mainFollows = () => FOLLOW.on;
function followFrom(m) { FOLLOW.top = m.scrollTop; FOLLOW.on = m.scrollTop + m.clientHeight >= m.scrollHeight - 1; }
if ($('#main')) $('#main').addEventListener('scroll', (e) => {
  const m = e.target;
  FOLLOW.on = followsEnd(FOLLOW.on, FOLLOW.top, m.scrollTop, m.clientHeight, m.scrollHeight);
  FOLLOW.top = m.scrollTop;
}, { passive: true });

/* ---------------------------------------------------------------- thread */
function newThread() {
  const parent = S.route.arg;
  $('#main').innerHTML = `<div class="page"><div class="head"><button data-go="${base()}${parent ? '/t/' + parent : ''}" data-back data-layer="ctrl" data-key="Backspace">Back to ${parent ? 'the thread' : esc(ws().name)}</button></div>
    <div class="conv"><h1>${parent ? 'New sub-thread' : 'New thread'}</h1><div class="mu" style="padding:12px 0 40px">${parent ? 'It starts from the work of the thread it comes from, on its own branch, and merges back into it. It is with the same agent.' : '<div id="withwho"></div>'}</div></div></div>`;   /* the message is typed in the chat part of the bottom panel */
  if (!parent) guard(agentPicker);   /* the main agent, or one of the specialists (agents.js) */
}
/* Whether a name is the thread's main agent (not a specialist). */
const isMain = (t, who) => !t.agent_id && who === t.who;
/* One rail colour per agent: the main agent takes the workspace colour, others a shade of it picked from the name. Only specialists get the line down the left. */
function rail(who, main) {
  if (main) return 'var(--ac)';
  const n = [...String(who)].reduce((a, c) => a + c.charCodeAt(0), 0) % 3;
  return `color-mix(in srgb, var(--ac) ${[65, 40, 20][n]}%, var(--mu))`;
}
/* The model that wrote a reply, beside the agent's name. On the thread's last message, once the agent has
   finished, it is a menu: picking another model has the reply written again on it, and the thread
   carries on with that model. */
function wrote(t, m, i) {
  const again = i === t.messages.length - 1 && !t.running && m.turn && (!m.turn.session || m.turn.at);
  if (!again) return m.model ? `<span class="mu">${esc(modelName(m.model))}</span>` : '';
  const list = ((S.models.sources || [])[0] || {}).models || [];
  const first = list.some((x) => x.id === m.model) ? '' : `<option value="" selected disabled>${esc(m.model ? modelName(m.model) : 'Model')}</option>`;
  return `<select id="remodel" aria-label="Model that wrote this reply. Pick another to have it written again" title="Pick another model to have this reply written again">${first}${list.map((x) => `<option value="${esc(x.id)}" ${x.id === m.model ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select>`;
}
/* One message of the thread. */
function message(t, m, i, last) {
  if (m.call) return callChat(t, m, last);
  if (m.onward) return `<div class="msg onward mu ${last}" data-i="${i}" title="${esc(m.text)}">${m.onward.experiment ? xonward(m.onward) : m.onward.fix ? 'Sent back by Swim to fix a failed check' : `Carried on by itself${m.onward.n ? `, turn ${m.onward.n} of ${m.onward.of}` : ''}`} · ${hour(m.time)}</div>`;   /* swim/onward.py */
  if (m.role === 'user') return `<div class="msg you ${last}" data-i="${i}">${cmdTags(m.commands, m.off)}${m.text ? `<div class="body">${md(m.text)}</div>` : ''}${attached(m.files)}
    <div class="who mu">${typeof youActs === 'function' ? youActs(t, m, i) : ''}${esc(acrossWho(t, m, acrossSeat(t), zeroName()))} · ${hour(m.time)}${m.edited ? ' · edited' : ''}</div></div>`;   /* rewind.js: fork, edit, delete */
  return `<div class="msg agent ${isMain(t, m.who) ? 'main' : ''} ${last}" data-i="${i}" style="--rail:${rail(m.who, isMain(t, m.who))}">
    <div class="who">${Life.face(m.who, { size: 20 })}<b>${esc(m.who)}</b>${wrote(t, m, i)}<span class="mu">${hour(m.time)}</span></div>
    <div class="body">${md(m.text)}</div>${blockCard(t, m, i)}${projected(t, m)}${consultedBlock(m)}${m.lesson && typeof lessonLine === 'function' ? lessonLine(t, m) : (m.learned || []).length && t.agent_id ? `<div class="learned cond">${esc(m.who)} updated <a href="${base()}/agents/${esc(t.agent_id)}" title="See what it changed, or undo it">${esc(m.learned.slice(0, 4).join(', '))}${m.learned.length > 4 ? ` and ${m.learned.length - 4} more` : ''}</a></div>` : ''}${typeof replyActs === 'function' && m.text ? replyActs(i) : ''}</div>`;   /* reply.js */
}
/* A thin line where the day changes, with that day beside it. */
/* Today and yesterday by name ("Today, December 14"), an older day by its weekday ("Thursday, December 10"). */
function daySep(iso) {
  const d = new Date(iso), now = new Date(), year = d.getFullYear() === now.getFullYear() ? {} : { year: 'numeric' };
  const days = Math.round((new Date(now.toDateString()) - new Date(d.toDateString())) / 864e5);
  const date = d.toLocaleDateString([], { day: 'numeric', month: 'long', ...year });
  const label = days === 0 ? `Today, ${date}` : days === 1 ? `Yesterday, ${date}` : d.toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long', ...year });
  return `<div class="daysep" role="separator"><span>${esc(label)}</span></div>`;
}
function threadParts(t) {
  const who = t.who || agentName();   /* the agent the thread is with */
  const on = t.run && t.run.model ? modelName(t.run.model) : '';   /* the model the turn runs on, once Claude Code names it */
  /* The conversation in pieces, drawn one by one (piecesDraw): a message with the day above it, then what follows them. */
  const far = acrossPlace(t.messages, t.started);   /* the threads Zero started in the projects, each under the reply that started it (across.js) */
  const pieces = t.messages.map((m, i) => {
    const last = i === t.messages.length - 1 ? 'last' : '';
    const sep = !i || new Date(m.time).toDateString() !== new Date(t.messages[i - 1].time).toDateString() ? daySep(m.time) : '';
    if (t.running && m.pending) return '';   /* waiting in the queue, shown above the box (dock.js) */
    return sep + message(t, m, i, last) + acrossCards(far[i]);
  });
  pieces.push(
    acrossCards(far[-1]),   /* started by the turn that still runs */
    /* the reply while it is written: the agent's last words so far, kept while a tool runs */
    (t.running && t.draft ? `<div class="msg agent ${isMain(t, who) ? 'main' : ''} drafting" style="--rail:${rail(who, isMain(t, who))}" aria-live="polite">
      <div class="who">${Life.face(who, { size: 20 })}<b>${esc(who)}</b>${on ? `<span class="mu">${esc(on)}</span>` : ''}<span class="mu">writing</span></div>
      <div class="body">${md(surfaceDraft(t.draft))}</div></div>` : ''),
    /* Claude Code's guess at what you will say next: a click puts it in the box, to send or change */
    /* The agent's word that the goal of the thread is met: the owner archives it, which writes its entry in History */
    (!t.running && t.suggest_archive && !t.archived ? `<div class="closing"><span>${esc(who)} suggests archiving this thread${t.mail ? ' and the email it is about' : ''}: ${esc(t.suggest_archive)}${t.work && t.work.ahead ? ' Its work is not merged yet.' : ''}${t.archives_in != null ? ` Swim archives it by itself ${archLeft(t.archives_in)}.` : ''}</span>${t.archives_in != null ? '<button id="keepnow" title="Swim will not archive it by itself until something is said here">Keep</button>' : ''}<button class="pill" id="archivenow">Archive</button></div>` : ''),
    /* !!later: held until the 5-hour window has room to spare; Swim looks every half hour */
    (!t.running && t.later ? `<div class="closing"><span>Later: this waits until the 5-hour window has room to spare. Swim looks every half hour.</span><button class="pill" id="startnow">Start now</button></div>`
      : !t.running && t.queued ? `<div class="closing"><span>In line: automated threads run one after the other. This one starts by itself when its turn comes.</span><button class="pill" id="startnow">Start now</button></div>` : ''),
    /* queued: the machine is short of memory and other turns are at work (ram.py); it starts by itself */
    (!t.running && t.tight && !t.later && !t.queued ? `<div class="closing"><span>Queued since ${esc(when(t.tight.since))}: ${t.tight.load != null ? `the server was busy, a load of ${t.tight.load} on ${t.tight.cores} cores, and Swim starts another turn only under ${t.tight.most}. This one starts by itself as soon as another turn ends or the load comes down.` : `the server had ${t.tight.free} MB of memory free, and Swim keeps ${t.tight.floor} MB before it starts another turn. This one starts by itself as soon as another turn ends or memory frees up.`}</span><button class="pill" id="startnow">Start now</button></div>` : ''),
    (!t.running && t.suggestion ? `<div class="suggest"><button type="button" id="suggest" data-text="${esc(t.suggestion)}" title="Put this in the message box">${esc(t.suggestion)}</button></div>` : ''),
    (t.approvals || []).filter((a) => !a.decision).map(approval).join(''),
    (t.running ? `<div class="working" role="status">${Life.icon((t.approvals || []).some((a) => !a.decision) ? 'asking' : 'working', { size: 12 })}<span>${esc(who)}${on ? ' · ' + esc(on) : ''} · ${(t.approvals || []).some((a) => !a.decision) ? 'Waiting for your answer' : esc(t.activity || 'Working')}</span><button id="stop" data-layer="ctrl" data-key="s">Stop</button></div>` : ''),
    (!t.running && (t.auth_retry || []).length ? signin('thread') : ''),
    limitCard(t), failedCard(t), stalledCard(t), contextCard(t),   /* blocks.js */
    typeof experimentCard === 'function' ? experimentCard(t) + raceCard(t) : '');   /* experiment.js */
  const msgs = pieces.join('');
  const done = t.tasks.filter((k) => k.status === 'done').length;
  const note = { run: who, block: 'Needs you' };
  const TASK = { run: 'working', block: 'waiting', done: 'done' };
  const plan = !t.tasks.length ? '' : `<div class="top"><div class="on">Plan</div><div class="mu" style="font-size:13px">${done} of ${t.tasks.length}</div></div>
    <div class="meter"><div style="width:${Math.round(100 * done / t.tasks.length)}%"></div></div>
    <div style="padding-top:6px">${t.tasks.map((k) => `<div class="task ${k.status} ${k.sub ? 'sub' : ''}" title="${esc(k.title)}">${TASK[k.status] ? Life.icon(TASK[k.status], { size: 10 }) : '<i></i>'}<span>${esc(k.title)}</span>${k.status === 'block' && k.id ? `<button class="unblock" data-unblock="${esc(k.id)}" title="Done what it asked? Mark the step done: the thread stops waiting on you">Mark done</button>` : `<small>${note[k.status] || ''}</small>`}</div>`).join('')}</div>`;
  return { msgs, pieces, plan };
}
/* Draw the conversation piece by piece: only a piece whose HTML changed is replaced. A reply being written does not
   draw again the messages above it, and what the owner selected or opened there stays. What was drawn is kept on the box.
   Never under the cursor: a piece the owner is typing in (a card's field, an answer) waits, its new HTML kept as `wait`,
   and is drawn when they leave it (`piecesLeft`). An action of theirs (S.last = '') draws everything at once. */
const PIECES = new Set();   /* the boxes drawn in pieces, for piecesLeft */
const piecesTyping = (x) => {
  const el = document.activeElement;
  return !!el && el !== document.body && x.nodes.some((n) => n.contains && n.contains(el))
    && (el.isContentEditable || el.matches('textarea, select, input:not([type=button], [type=submit], [type=checkbox], [type=radio], [type=reset])'));
};
function piecesPut(box, x, html) {
  const tpl = document.createElement('template');
  tpl.innerHTML = html;
  const nodes = [...tpl.content.childNodes], at = x.nodes.find((n) => n.parentNode === box) || null;
  box.insertBefore(tpl.content, at);
  x.nodes.forEach((n) => n.remove());
  Object.assign(x, { html, nodes, wait: null });
}
function piecesDraw(box, pieces) {
  const old = box.pieces || [], tpl = document.createElement('template');
  if (!box.pieces) box.textContent = '';
  PIECES.add(box);
  box.pieces = pieces.map((html, i) => {
    const was = old[i];
    if (was && was.html === html) { was.wait = null; return was; }
    if (was && piecesTyping(was)) { was.wait = html; return was; }   /* drawn once the owner leaves it */
    tpl.innerHTML = html;
    const nodes = [...tpl.content.childNodes];
    let next = null;   /* the first node still there after this piece's place: the new one goes before it */
    for (let j = i + 1; j < old.length && !next; j++) next = old[j].nodes.find((n) => n.parentNode === box) || null;
    box.insertBefore(tpl.content, next);
    if (was) was.nodes.forEach((n) => n.remove());
    return { html, nodes };
  });
  old.slice(pieces.length).forEach((x) => x.nodes.forEach((n) => n.remove()));
}
/* The owner left a field: a piece that waited for them is drawn now, the page kept where it was. */
function piecesLeft() {
  for (const box of [...PIECES]) {
    if (!box.isConnected) { PIECES.delete(box); continue; }
    for (const x of box.pieces || []) {
      if (!x.wait || piecesTyping(x)) continue;
      const main = box.closest('#main') || document.scrollingElement, top = main.scrollTop;
      piecesPut(box, x, x.wait);
      if (typeof surfaceFill === 'function') x.nodes.forEach((n) => n.querySelectorAll && n.querySelectorAll('[data-surface]:empty').forEach(surfaceFill));
      main.scrollTop = top;
    }
  }
}
document.addEventListener('focusout', () => setTimeout(piecesLeft, 0));   /* once the focus has landed: still in the piece, it waits */
/* What is on screen already says this: a card changed in place, or typed in. The next refresh draws nothing again. */
function threadDrawn(t) {
  const p = threadParts(t), kept = $('#msgs') && $('#msgs').pieces;
  S.last = p.msgs + p.plan;
  if (kept && kept.length === p.pieces.length) kept.forEach((x, i) => { x.html = p.pieces[i]; x.wait = null; });
}
/* The floating bar of any conversation (an agent's thread, a mail conversation): once its title has scrolled away, a
   small bar holds the top of it. `list` starts it with the thread list's toggle (shown while the list is closed),
   `back` ({ go, name }) a back icon left of the title, `faces` are who is in it, at most `most` of them and "+N" for the
   rest, `actions` its icon buttons. */
function floatBar({ title, faces = [], most = 4, actions = '', list = false, back = null }) {
  const more = faces.length - most;
  return `${list ? `<button class="icon tbtlist" data-tlist title="Show the threads" aria-label="Show the threads">${ICON.list}</button>` : ''}${back ? `<button class="icon tbback" data-go="${esc(back.go)}" title="Back to ${esc(back.name)}" aria-label="Back to ${esc(back.name)}">${ICON.back}</button>` : ''}<span class="nm">${esc(title)}</span>
    <span class="faces">${faces.slice(0, more > 0 ? most : faces.length).join('')}${more > 0 ? `<span class="more mu" title="${more} more">+${more}</span>` : ''}</span>${actions}`;
}
/* Shows the bar once `title` has scrolled out of #main, above it. */
function floatWatch(bar, title) {
  new IntersectionObserver(([e]) => bar.classList.toggle('on', !e.isIntersecting && e.boundingClientRect.top < e.rootBounds.top), { root: $('#main'), threshold: 0 }).observe(title);
}

/* An agent's thread: its title, the agents in it, splitting off a sub-thread, archiving and the Merge button. */
function topBar(t) {
  const names = [...new Set([t.who || agentName(), ...t.messages.filter((m) => m.role !== 'user').map((m) => m.who)])];
  return floatBar({ title: t.title, list: true, back: backTo(), faces: names.map((n) => `<span title="${esc(n)}" aria-label="${esc(n)}">${Life.face(n, { size: 18 })}</span>`),
    actions: `${planButton(t)}<button class="icon" data-go="${base()}/new/${t.id}" title="Split off a sub-thread" aria-label="Split off a sub-thread">${ICON.split}</button>
    <button class="icon" data-archive title="${t.archived ? 'Move to inbox' : 'Archive'}" aria-label="${t.archived ? 'Move to inbox' : 'Archive'}">${ICON.archive}</button>${mergeButton(t)}` });
}
/* The plan sits right of the conversation. Where there is no room for it there (the columns would wrap and push it
   under the messages), it folds into a button of the floating bar and of the head, "4/8" for how far it got, which opens
   it as a popover: the #plan aside itself is moved there and back, so every redraw keeps reaching it. */
const PLAN_ROOM = 420 + 80 + 260;   /* .conv's basis, the gap, .plan's basis (thread.css): below it the plan would wrap */
function planButton(t) {
  if (!t.tasks.length) return '';
  const done = t.tasks.filter((k) => k.status === 'done').length;
  const what = `Plan: ${done} of ${t.tasks.length} done`;
  return `<button class="icon planbtn" data-plan title="${what}" aria-label="${what}">${ICON.plan}<span>${done}/${t.tasks.length}</span></button>`;
}
function planFoldWatch() {
  const cols = $('.cols'), page = $('.tpage');
  if (planFoldWatch.seen) planFoldWatch.seen.disconnect();   /* the page drawn before */
  (planFoldWatch.seen = new ResizeObserver(() => {
    const fold = cols.clientWidth < PLAN_ROOM;
    if (page.classList.contains('planfold') === fold) return;
    page.classList.toggle('planfold', fold);
    if (!fold) planClose();
  })).observe(cols);
}
window.addEventListener('hashchange', planClose);   /* left the thread: the popover goes with it */
function planClose() {
  const box = document.getElementById('planpop');
  if (!box) return;
  const plan = box.querySelector('#plan'), cols = $('.cols');
  if (plan && cols) cols.append(plan);
  box.remove();
  if (box.away) { document.removeEventListener('pointerdown', box.away, true); document.removeEventListener('keydown', box.key, true); }
}
function planOpen(from) {
  if (document.getElementById('planpop')) return planClose();
  const plan = $('#plan');
  if (!plan) return;
  const box = overlay('planpop', { modal: false }), r = from.getBoundingClientRect();
  box.append(plan);
  box.style.top = Math.round(r.bottom + 6) + 'px';
  box.style.left = Math.round(Math.max(8, Math.min(window.innerWidth - 328, r.right - 320))) + 'px';
  box.away = (e) => { if (!box.contains(e.target) && !e.target.closest('[data-plan]')) planClose(); };
  box.key = (e) => { if (e.key === 'Escape') { e.preventDefault(); planClose(); } };
  setTimeout(() => { document.addEventListener('pointerdown', box.away, true); document.addEventListener('keydown', box.key, true); });
}
/* After a merge hit conflicts, the button has the agent fix them and merge. */
const CONFLICT = {};   /* thread id -> the branch it clashed with */
function mergeButton(t) {
  const w = t.work;
  if (!w || !w.ahead || t.running) return '';
  return `<button class="pill" data-merge>${CONFLICT[t.id] ? 'Fix and merge' : 'Merge'}</button>`;
}
async function merge(path, t, b) {
  b.disabled = true;
  try {
    if (CONFLICT[t.id]) return await fixMerge(path, t);
    await api(path + '/merge', 'POST');
  } catch (err) {
    if (!err.data?.conflict) throw err;
    /* the branches clash: the agent settles it and merges, no question asked */
    CONFLICT[t.id] = err.data.into;
    await fixMerge(path, t);
  } finally { await thread(false); }
}
async function fixMerge(path, t) {
  const into = CONFLICT[t.id];
  await api(path + '/messages', 'POST', { text: `Merging this thread into ${into} hit conflicts. Merge ${into} into your branch, fix the conflicts and commit. Then merge this thread by calling POST $SWIM_URL${'/api' + path}/merge (header X-Swim: 1), and tell me the result.` });
  delete CONFLICT[t.id];
}
/* The Merge button under the title; once scrolled, the top bar holds it. */
function mergeFloat(t) {
  const b = mergeButton(t);
  return b && `<span>${t.work.ahead} commit${t.work.ahead === 1 ? '' : 's'} to merge</span>${b}`;
}
/* The thread's branch: what waits to be merged and where, its parent and its sub-threads. Splitting off a sub-thread is
   the icon beside Archive (and in the top bar once scrolled). */
function workLine(t) {
  const w = t.work, link = (x) => `<button class="link" data-go="${base()}/t/${x.id}">${esc(x.title)}</button>`;
  const lines = [];
  if (t.parent_thread) lines.push(`<span>Sub-thread of ${link(t.parent_thread)}</span>`);
  /* Zero starts work in any project: the thread it started says where it came from, and Zero's thread lists them */
  if (t.origin_thread) lines.push(`<span>Started from ${esc(zeroName())}'s thread: <button class="link" data-go="#/w/zero/t/${t.origin_thread.id}">${esc(t.origin_thread.title)}</button></span>`);
  if (w) {
    const n = `${w.ahead} commit${w.ahead === 1 ? '' : 's'}`;
    const state = w.ahead && t.merge_held ? `${n} to merge into <code>${esc(w.into)}</code>, once its thread's turn ends`
      : w.ahead ? `${n} to merge into <code>${esc(w.into)}</code>`
      : w.merged ? `merged into <code>${esc(w.into)}</code>` : 'nothing to merge yet';
    lines.push(`<span>Branch <code>${esc(w.branch)}</code>, ${state}</span>`);
  }
  if ((t.children || []).length) lines.push(`<span>Sub-threads: ${t.children.map(link).join(', ')}</span>`);
  if (typeof goalLine === 'function') lines.push(goalLine(t));   /* goallink.js: the goal of the owner's list it works toward */
  return lines.filter(Boolean).map((l) => `<div class="inline">${l}</div>`).join('');
}
async function thread(fresh, given) {   /* given: the thread as the page holds it, changed by what its turn said (pulse.js) */
  /* A card's answer or a send reads the thread again once the server answered: by then the owner may have left it
     (Home, another page). Nothing to read then, or it asks for a thread "undefined" and the page alerts "not found". */
  if (S.route.page !== 'thread') return;
  const path = `/ws/${S.route.wid}/threads/${S.route.arg}`;
  if (given && given.id !== S.route.arg) return;
  if (fresh && !given && keptAnswer(path)?.id === S.route.arg && PROJ_ROLE !== 'projector') {   /* been here: drawn at once as it was, then as it is */
    await thread(true, keptAnswer(path));
    thread(false).catch(() => {});
    return;
  }
  const t = given || await api(path);
  if (S.route.page !== 'thread' || `/ws/${S.route.wid}/threads/${S.route.arg}` !== path) return;   /* left while it was read */
  S.thread = t; sendLabel();   /* "Add to queue" while the agent works */
  /* The projector's own window (windows.js) shows no conversation: it takes the thread's projections and draws nothing
     else, so it follows the main window as fast as the thread is read. */
  if (PROJ_ROLE === 'projector') { projectNew(t); projector(); return; }
  if (fresh) {
    planClose();   /* a plan opened as a popover goes back with the page it came from */
    S.last = '';   /* the page is drawn anew: a refresh that ran while it loaded must not pass for it, or the messages stay empty */
    $('#main').innerHTML = `<div class="tpage ${S.tlist ? 'listed' : ''}"><nav class="tlist" id="tlist" aria-label="Threads in ${esc(seated().name)}"><div class="tlhead"><span class="inline"><span class="tlslot"></span><button class="icon" data-go="${home()}" aria-label="Home of ${esc(seated().name)}" title="Home">${ICON.home}</button></span>
        <span class="seg" role="group" aria-label="Which threads"><button data-tall="0" aria-pressed="${!S.tall}" title="Working, waiting on you, unread, or touched in the last two days">Recent</button><button data-tall="1" aria-pressed="${S.tall}" title="The 20 most recent">All</button></span></div><input class="field tlsearch" id="tlq" type="search" placeholder="Search threads" aria-label="Search threads" autocomplete="off" spellcheck="false"><div id="tlrows"></div></nav><div class="page">
      <div class="head" style="padding-bottom:44px"><div class="inline"><span class="tlslot"><button class="icon" id="tlisttoggle" aria-pressed="${S.tlist}" aria-label="${S.tlist ? 'Hide' : 'Show'} the threads" data-layer="ctrl" data-key="l" data-label="Threads">${ICON.list}</button></span>${(() => { const b = backTo(); return `<button class="back" data-go="${b.go}" data-back data-layer="ctrl" data-key="Backspace" aria-label="Back to ${esc(b.name)}">${ICON.back}<span>${esc(b.name)}</span></button>`; })()}</div><span class="inline headacts"><span id="planslot"></span><button class="icon" id="splitoff" title="Split off a sub-thread: a thread of its own that starts from this one's work and merges back into it" aria-label="Split off a sub-thread">${ICON.split}</button><button class="archivebtn" id="archive" data-layer="ctrl" data-key="i"></button></span></div>
      <div class="cols"><div class="conv">
        <div class="tbar" id="tbar"></div>
        <input class="title-edit" id="title" aria-label="Thread title">
        <div class="mu with" id="with"></div>
        <div class="work" id="work"></div>
        <div class="mergefloat" id="mergefloat"></div>
        <div class="msgs" id="msgs" aria-live="polite"></div>
      </div><aside class="plan" id="plan" aria-label="Plan"></aside></div></div></div>`;
    /* The toggle sits on the list's side while the list is open, and in the thread's head when it is closed. */
    const seat = () => $(S.tlist ? '#tlist .tlslot' : '.page .head .tlslot').append($('#tlisttoggle'));
    seat();
    $('#tlist .seg').onclick = (e) => { const b = e.target.closest('[data-tall]'); if (!b) return; guard(async () => {
      S.tall = b.dataset.tall === '1'; localStorage.setItem('tlistall', S.tall ? '1' : '0');
      $('#tlist .seg').querySelectorAll('button').forEach((x) => x.setAttribute('aria-pressed', x === b));
      await threadList();
    }); };
    $('#tlq').value = S.tq || '';
    $('#tlq').oninput = () => { clearTimeout(S.tqwait); S.tqwait = setTimeout(() => guard(async () => { S.tq = $('#tlq').value; await threadList(); }), 200); };   /* each search reads every thread */
    $('#tlq').onkeydown = (e) => { if (e.key === 'Escape' && $('#tlq').value) { e.stopPropagation(); $('#tlq').value = ''; $('#tlq').oninput(); } };
    $('#tlisttoggle').onclick = () => guard(async () => {
      S.tlist = !S.tlist; localStorage.setItem('tlist', S.tlist ? '1' : '0');
      $('.tpage').classList.toggle('listed', S.tlist); seat();
      $('#tlisttoggle').setAttribute('aria-pressed', S.tlist);
      $('#tlisttoggle').setAttribute('aria-label', `${S.tlist ? 'Hide' : 'Show'} the threads`);
      place();   /* the conversation moved: the bottom panel follows it */
      await threadList();
    });
    $('#msgs').onclick = (e) => { const b = e.target.closest('[data-proj]'); if (b) openProjection((S.thread.projections || []).find((p) => p.id === b.dataset.proj)); };
    $('#title').value = t.title;
    floatWatch($('#tbar'), $('#title'));
    planFoldWatch();
    $('.tpage .page').addEventListener('click', (e) => { const b = e.target.closest('[data-plan]'); if (b) planOpen(b); });
    $('.conv').addEventListener('click', (e) => { const b = e.target.closest('[data-merge]'); if (b) guard(() => merge(path, S.thread, b)); if (e.target.closest('[data-archive]')) $('#archive').click(); if (e.target.closest('[data-tlist]')) $('#tlisttoggle').click(); });
    const withWho = `<a href="${base()}/agents${t.agent_id ? '/' + esc(t.agent_id) : ''}">${Life.face(t.who || agentName(), { size: 20 })}${esc(t.who || agentName())}</a>`;
    $('#with').innerHTML = acrossWith(t, withWho) || `You and ${withWho}.`;   /* a thread Zero started says so, and where it is kept (across.js) */
    $('#title').onchange = () => guard(() => api(path, 'PATCH', { title: $('#title').value }));
    $('#splitoff').onclick = () => go(`${base()}/new/${S.thread.id}`);   /* the thread on screen, whichever it is now */
    $('#archive').onclick = () => guard(async () => {
      if (S.thread.archived) await api(path, 'PATCH', { archived: false });
      else if (!await archiveThread(S.route.wid, S.thread)) return;   /* work not merged: the owner chose to keep the thread */
      go(home());
    });
  }
  if (!$('#msgs')) return;
  /* Swim names the thread again after a reply, in the background: the title follows, unless the owner is typing one */
  if ($('#title').value !== t.title && document.activeElement !== $('#title')) $('#title').value = t.title;
  projectNew(t); projector();
  const arch = t.archived ? 'Move to inbox' : 'Archive';
  if ($('#archive').title !== arch) { $('#archive').title = arch; $('#archive').innerHTML = `${ICON.archive}<span>${arch}</span>`; }
  for (const [id, html] of [['work', workLine(t)], ['mergefloat', mergeFloat(t)], ['tbar', topBar(t)], ['planslot', planButton(t)]]) {
    const el = $('#' + id);
    if (el.dataset.html !== html) { el.innerHTML = html; el.dataset.html = html; }
  }
  picker();   /* the thread's model and how full its context is */
  if (fresh) threadList().catch(() => {});   /* the conversation shows without waiting for the list beside it */
  else if (!given) await threadList();
  if (!$('#msgs') || S.thread !== t) return;   /* left, or read again, while the list loaded */
  /* worked out only now, after the waits: what the owner typed in a questions card meanwhile is in it. Worked out
     before, it drew the card without the last letters, and the next refresh put them back. */
  const { msgs, pieces, plan } = threadParts(t);
  if (msgs + plan === S.last) return;
  const grew = S.last !== '', main = $('#main');
  const end = mainFollows();   /* scrolled up to read, even a little: left there */
  if (!S.last.trim()) $('#msgs').pieces = null;   /* asked to draw it all again: what is on screen was changed in place */
  S.last = msgs + plan;
  const keep = typing();
  const top = main.scrollTop;
  piecesDraw($('#msgs'), pieces);
  $('#msgs').querySelectorAll('[data-surface]:empty').forEach(surfaceFill);   /* a surface drawn already goes back at once (a2ui.js): its field gets the focus back */
  main.scrollTop = top;   /* a message on screen drawn again took the browser's anchor with it, which threw the page near its top */
  keep();
  $('#plan').innerHTML = plan;
  $('#plan').style.display = plan ? '' : 'none';
  if (!plan) planClose();
  /* a step that needs the owner: once they have done it, they say so, and the thread stops waiting on them */
  $('#plan').onclick = (e) => { const b = e.target.closest('[data-unblock]'); if (b) guard(async () => { b.disabled = true; await api(`/ws/${S.route.wid}/records/task/${b.dataset.unblock}`, 'PATCH', { fields: { status: 'done' } }); await thread(false); }); };
  if ($('#stop')) $('#stop').onclick = () => guard(() => api(path + '/stop', 'POST'));
  if ($('#remodel')) $('#remodel').onchange = () => guard(async () => {
    $('#remodel').disabled = true;
    try { await api(path + '/regenerate', 'POST', { model: $('#remodel').value }); } finally { S.last = ' '; await thread(false); }   /* drawn again either way: a refusal puts the menu back */
  });
  if ($('#startnow')) $('#startnow').onclick = () => guard(async () => { await api(path + '/start', 'POST'); await thread(false); });
  if ($('#keepnow')) $('#keepnow').onclick = () => guard(async () => { await keepThread(S.route.wid, S.thread.id); await thread(false); });
  if ($('#archivenow')) $('#archivenow').onclick = () => guard(async () => { if (await archiveThread(S.route.wid, S.thread)) go(home()); });
  if ($('#suggest')) $('#suggest').onclick = () => { const el = $('#say'); el.value = $('#suggest').dataset.text; grow(el); el.focus(); };
  if (grew && end) main.scrollTo({ top: main.scrollHeight, behavior: 'smooth' });
}
/* The conversation is drawn again while the owner may be typing in it (a question's answer):
   the field they were in gets its focus, text and caret back in the new drawing. */
function typing() {
  const el = document.activeElement;
  if (el && el.matches('.emed') && $('#msgs').contains(el)) {   /* an email's text (contenteditable): the caret is kept as a count of characters */
    const key = el.closest('[data-block]').dataset.block, n = [...el.closest('[data-block]').querySelectorAll('.emed')].indexOf(el);
    const sel = getSelection(), count = (node, off) => { const r = document.createRange(); r.selectNodeContents(el); r.setEnd(node, off); return r.toString().length; };
    const ok = sel.rangeCount && el.contains(sel.anchorNode) && el.contains(sel.focusNode);
    const a = ok ? count(sel.anchorNode, sel.anchorOffset) : null, b = ok ? count(sel.focusNode, sel.focusOffset) : null;
    return () => {
      const again = [...$('#msgs').querySelectorAll('[data-block]')].find((x) => x.dataset.block === key);
      const f = again && again.querySelectorAll('.emed')[n];
      if (!f || f === el || !f.isContentEditable) return;
      f.focus({ preventScroll: true });
      if (a == null) return;
      const find = (at) => { const w = document.createTreeWalker(f, NodeFilter.SHOW_TEXT); let left = at, x; while ((x = w.nextNode())) { if (left <= x.length) return [x, left]; left -= x.length; } return [f, f.childNodes.length]; };
      const [n1, o1] = find(a), [n2, o2] = find(b), r = document.createRange();
      r.setStart(n1, o1); r.setEnd(n2, o2); sel.removeAllRanges(); sel.addRange(r);
    };
  }
  if (!el || !el.matches('input, textarea') || !$('#msgs').contains(el)) return () => {};
  const block = el.closest('[data-block]'), fields = block ? [...block.querySelectorAll('input, textarea')] : [];
  const at = fields.indexOf(el), { value, selectionStart: a, selectionEnd: b } = el;
  if (at < 0) return () => {};
  const key = block.dataset.block;
  return () => {
    const again = [...$('#msgs').querySelectorAll('[data-block]')].find((x) => x.dataset.block === key);
    const f = again && again.querySelectorAll('input, textarea')[at];
    if (!f) return;
    if (f.value !== value) f.value = value;
    f.focus({ preventScroll: true });
    try { f.setSelectionRange(a, b); } catch (err) { /* a field with no caret */ }
  };
}

/* The workspace's threads beside the one on screen, when the owner shows them. Sub-threads sit
   under their parent. Shown, the list pushes the thread to the right; the bottom panel follows. */
const RECENT = 2 * 24 * 3600 * 1000;   /* "Recent": touched in the last two days, or still asking for attention */
async function threadList() {
  const box = $('#tlrows');
  if (!box || !S.tlist) return;
  /* A search looks through every thread, archived ones too, by its title and what was said in it, whatever Recent or All says. */
  const q = (S.tq || '').trim();
  const every = await api(`/ws/${seatId()}/threads${q ? '?q=' + encodeURIComponent(q) : ''}`);   /* newest first; in Zero, with the threads it started in the projects (`across`) */
  if (seatId() === 'zero') PULSE.far = [...new Set(every.filter((t) => t.across).map((t) => t.across.workspace))];
  if (!$('#tlrows') || q !== (S.tq || '').trim()) return;   /* typed on while it loaded */
  const shown = q ? every
    : S.tall ? every.slice(0, 20)
    : every.filter((t) => t.id === S.route.arg || t.running || t.approval || t.needs_you || t.unread || t.focus || Date.now() - new Date(t.updated) < RECENT);
  const order = threadTree(shown, q ? shown : every, (t) => !!q || t.id === S.route.arg);   /* a background thread shows under its parent, or found, or on screen */   /* inbox.js: a sub-thread under its parent, brought back unless archived */
  const html = `${order.map(([t, depth]) => {
    const on = t.id === S.route.arg && (t.across ? t.across.workspace : seatId()) === S.route.wid;
    const state = t.running && !t.approval ? Life.icon('working', { size: 9, label: 'Working' })
      : t.approval ? Life.icon('asking', { size: 9, label: 'Waiting for permission' })
        : t.needs_you ? Life.icon('waiting', { size: 9, label: 'Needs you' })
      : t.unmerged ? `<span style="color:${t.unread ? 'var(--ac)' : 'var(--mu)'}">${Life.icon('idle', { size: 7, label: 'Work waiting to be merged' })}</span>`
      : t.later ? `<span class="mu" title="Later: waits for the 5-hour window to have room">◷</span>`
      : t.queued ? `<span class="mu" title="In line: starts after the automated threads before it">◷</span>`
      : t.tight ? `<span class="mu" title="Queued: starts when the server has memory and processor to spare">◷</span>`
      : t.unread ? `<span style="color:var(--ac)">${Life.icon('done', { size: 6 })}</span>`
      : t.archived ? `<span class="mu arch" title="Archived">${ICON.archive}</span>` : '';
    const row = `<button class="trow ${depth ? 'sub' : ''} ${on ? 'on' : ''} ${t.unread ? 'unread' : ''} ${t.focus ? 'focus' : ''} look-${threadLook(t)}" style="--depth:${depth}" ${on ? 'aria-current="page"' : ''} data-go="${threadAt(t)}" title="${esc((t.across ? t.across.num + ' ' + t.across.name + ' · ' : '') + t.title + (t.focus ? ' · In focus: ' + t.focus : ''))}">
      <span class="mark">${state}</span><span class="nm">${t.across ? `<span class="wstag" style="--tag:${accent(t.across.colour)}">${esc(t.across.num)}</span>` : ''}${t.focus ? '<span class="fmark" aria-label="In focus"></span>' : ''}${whyIcon(t)}${esc(t.title)}${bgTag(t)}${artBadge(t.artefacts)}${t.hit ? `<span class="hit">${esc(t.hit)}</span>` : ''}</span><span class="time cond">${when(t.updated)}</span></button>`;
    /* it looks finished (its agent said so, or Tidy at night): an Archive button shows on hover, and Noctambulist's countdown (archive.js) */
    return archLine(t, row);
  }).join('') || `<div class="mu label">${q ? 'No thread matches.' : 'No recent thread.'}</div>`}
  <button class="trow new" data-go="${home()}/new"><span class="mark">+</span><span class="nm">New thread</span></button>`;   /* sticky: always at the bottom of the list (thread.css) */
  if (box.dataset.html === html) return;
  box.innerHTML = html; box.dataset.html = html;
  box.onclick = (e) => {
    const k = e.target.closest('[data-tkeep]');
    if (k) {
      const one = every.find((t) => t.id === k.dataset.tkeep);
      return guard(async () => { k.disabled = true; await keepThread(one.across ? one.across.workspace : seatId(), one.id); await threadList(); });
    }
    const b = e.target.closest('[data-tarchive]');
    if (!b) return;
    guard(async () => {
      b.disabled = true;
      const one = every.find((t) => t.id === b.dataset.tarchive);
      try { if (!await archiveThread(one.across ? one.across.workspace : seatId(), one)) return; } finally { b.disabled = false; }
      if (b.dataset.tarchive === S.route.arg) go(home()); else await threadList();
    });
  };
}
