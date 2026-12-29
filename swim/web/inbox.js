'use strict';

/* How a thread's title reads, here and in the thread list: bold when it waits on the owner (a card to answer, an
   approval), italic when it looks finished and ready to archive, white while it is not finished, muted once archived. */
const STALE = 7 * 24 * 3600 * 1000;   /* untouched this long: red, not bold */
function threadLook(t) {
  if (!t.archived && !t.running && !t.approval && Date.now() - new Date(t.updated) > STALE) return 'stale';
  if (t.approval || (t.needs_you && !t.running && t.why !== 'lock' && !t.nightly)) return 'asks';   /* a tool refused, the nightly pass: not bold */
  if (t.archived) return 'gone';
  if (t.suggest_archive && !t.running) return 'ready';
  return 'open';
}

/* What a thread needs of the owner, as one small icon (`why` from swim/blocks.py, set when its turn ends): a reply to
   give (the return key), something blocked, a lock (a permission to give, a sign-in missing), a go-ahead waited for (an
   hourglass), something broken. Shown left of the title in the Home list and the thread list; nothing when it needs nothing. */
const WHY = {
  reply: 'Needs your answer', blocked: 'Something is blocked', lock: 'Needs a permission or a sign-in',
  waiting: 'Waiting for your go-ahead', error: 'Something broke: the turn did not complete',
  stalled: 'Stalled: it carried on by itself and stopped short of the plan',
};
function whyIcon(t) {
  const k = t.approval ? 'lock' : t.needs_you && !t.running ? (t.why || 'reply') : '';
  if (!WHY[k]) return '';
  const label = t.approval ? `Wants to use ${t.approval}` : WHY[k];
  return `<span class="why why-${k}" title="${esc(label)}" aria-label="${esc(label)}" role="img">${ICON['why_' + k]}</span>`;
}

/* Sub-threads stay under the thread they came from (`parent`), in every list of threads. `rows` are the threads a list
   shows, `every` those a missing parent is looked for in: a parent left out (older, past a cut) comes back with its
   sub-thread; an archived one is not in `every`, and its sub-thread stands alone. Gives the families, the freshest
   first, each placed where its newest member would be: `{ at, rows: [[thread, depth], …] }`, the parent first. */
/* A background thread (only agents talk there, swim/store.py `quiet`) that needs nothing of the owner is no family of its
   own: it shows only under its parent, wherever that one shows, with its tag. `loud` says which show all the same (the one
   on screen, a search's results). */
function bgQuiet(t) { return !!t.background && !t.approval && !t.needs_you; }
function bgTag(t) { return t.background ? '<span class="bgtag" title="Only agents talk there: it shows in your lists when it needs you">background</span>' : ''; }
function threadFamilies(rows, every = rows, loud = () => false) {
  const threadUp = (t) => t.parent || t.reports?.thread || null; // a run of a series (clock.py) sits under the thread it reports to
  const hush = (t) => bgQuiet(t) && !loud(t);
  const by = new Map(every.map((t) => [t.id, t])), keep = new Set(rows.filter((t) => !hush(t)));
  for (const t of [...keep]) for (let p = by.get(threadUp(t)), n = 0; p && n < 10; p = by.get(threadUp(p)), n++) keep.add(p);
  const all = [...keep].sort((a, b) => (b.updated > a.updated ? 1 : b.updated < a.updated ? -1 : 0));
  const ids = new Set(all.map((t) => t.id)), mine = new Map(all.map((t) => [t.id, t]));
  const quiet = every.filter(hush);
  const kids = (id) => [...all.filter((t) => threadUp(t) === id && t.id !== id), ...quiet.filter((t) => threadUp(t) === id && !ids.has(t.id))];
  const top = (t) => { for (let n = 0; threadUp(t) && ids.has(threadUp(t)) && n < 10; n++) t = mine.get(threadUp(t)); return t; };
  const seen = new Set(), out = [];
  for (const t of all) {
    const r = top(t);
    if (seen.has(r.id)) continue;
    seen.add(r.id);
    const fam = { at: t.updated, rows: [] }, add = (x, d) => { if (fam.rows.some(([y]) => y === x)) return; fam.rows.push([x, d]); kids(x.id).forEach((k) => add(k, Math.min(d + 1, 3))); };
    add(r, 0); out.push(fam);
  }
  return out;
}
const threadTree = (rows, every, loud) => threadFamilies(rows, every, loud).flatMap((f) => f.rows);
/* Lists cut into sections (Needs you, Working…): a family goes whole to the first section one of its members belongs to. */
function familySections(threads, tests, every = threads) {
  const fams = threadFamilies(threads.filter((t) => tests.some((f) => f(t))), every), out = tests.map(() => []);
  for (const f of fams) {
    const i = Math.min(...f.rows.map(([t]) => { const k = tests.findIndex((g) => g(t)); return k < 0 ? tests.length : k; }));
    out[Math.min(i, tests.length - 1)].push(f);
  }
  return out;
}

/* ----------------------------------------------------------------- inbox */
/* The Home list, by who waits on whom. "For you" first, one list ranked: a person who wrote and is waiting (mail.person,
   sorted urgent or important by Zero, or in focus), then the same with a reply Swim already prepared (a click away),
   then a thread whose agent asks the owner something (a question, a go-ahead, an approval it waits on now, a turn that
   broke) in the last week. A thread an agent started is rarely worth more than what a person sends. A tool refused
   mid-turn (`why` lock), Noctambulist's nightly pass and a question left a week stay with the rest, their icon on the
   line. Within a rank, what Focus picked first, then the newest. Alerts (a machine's urgent mail: a build failed, a
   card refused) fold apart under it, the same alert once with its count. Then Working, Later, Today, Earlier. */
const ASKS = 7 * 24 * 3600 * 1000;   /* a thread's question older than this leaves "For you" */
function forYou(t) {
  if (t.approval) return true;
  return t.needs_you && !t.running && !t.nightly && (t.why || 'reply') !== 'lock' && Date.now() - new Date(t.updated) < ASKS;
}
/* An alert's family: the same sender and the same subject once its numbers and ids are out ("Build failed for x" ×3). */
const alertKind = (c) => `${c.from}|${String(c.subject).toLowerCase().replace(/[\d#()[\]:,.-]+/g, ' ').replace(/\s+/g, ' ').trim()}`;
function alertRows(convs) {
  const by = new Map();
  for (const c of convs.sort((a, b) => (b.date > a.date ? 1 : -1))) {
    const k = alertKind(c);
    if (by.has(k)) by.get(k).also++;
    else by.set(k, { ...c, also: 0 });
  }
  return [...by.values()];
}
function inboxRows(threads, convs = []) {
  const at = (x) => x.key ? x.date : x.at;   /* a mail conversation has a key; a family of threads its newest member's date */
  const calm = (t) => !t.running && !t.later && !t.queued && !t.tight && !forYou(t);
  const tests = [
    forYou,
    (t) => t.running && !t.approval,
    (t) => (t.later || t.queued || t.tight) && !t.running && !forYou(t),   /* sent with !!later: they wait for the 5-hour window to have room; or automated, in line (waitline.py); or queued for memory or the processor (ram.py) */
    (t) => calm(t) && isToday(t.updated),
    (t) => calm(t) && !isToday(t.updated),
  ];
  const [you, work, later, today, earlier] = familySections(threads, tests);   /* a sub-thread stays under its parent, the family in its most pressing section */
  const people = convs.filter((c) => c.attn === 'you'), alerts = convs.filter((c) => c.attn === 'alert'), rest = convs.filter((c) => !c.attn);
  const rank = (x) => x.key ? (x.draft ? 1 : 0) : 2;
  const focused = (x) => x.key ? !!x.focus : x.rows.some(([t]) => t.focus);
  const ranked = [...people, ...you].sort((a, b) => rank(a) - rank(b) || focused(b) - focused(a) || (at(b) > at(a) ? 1 : -1));
  const by = (xs) => xs.sort((a, b) => (at(b) > at(a) ? 1 : -1));
  const groups = [
    ['For you', ranked, true],
    ['Alerts', alertRows(alerts), false, true],
    ['Working', work],
    ['Later', later],
    ['Today', by([...today, ...rest.filter((c) => isToday(c.date))])],
    ['Earlier', by([...earlier, ...rest.filter((c) => !isToday(c.date))])],
  ].filter((g) => g[1].length);
  if (!groups.length) return `<div class="empty">${Life.icon('sending', { size: 36, board: true })}<span>Nothing here yet. Start a thread to talk to ${esc(agentName())}.</span></div>`;
  const one = (x) => x.key ? mailRow(x) : `<div class="family">${x.rows.map(([t, depth]) => {   /* mail.js draws a conversation */
      const meta = t.focus && calm(t) ? esc(t.focus) : t.approval ? `Wants to use ${esc(t.approval)}` : t.running ? esc(t.activity || 'Working') : t.later ? 'Waits for room' : t.queued ? 'In line' : t.tight ? (t.tight === 'load' ? 'Queued: the server is busy' : 'Queued: waits for memory') : t.tasks_total ? (t.tasks_done === t.tasks_total ? 'Done' : `${t.tasks_done} of ${t.tasks_total}`) : t.goal ? `<span title="${esc('For your goal: ' + t.goal)}">${esc(t.goal)}</span>` : '';
      const state = t.running && !t.approval ? Life.icon('working', { size: 10, label: 'Working' })
        : t.approval ? Life.icon('asking', { size: 10, label: 'Waiting for permission' })
        : t.needs_you ? Life.icon('waiting', { size: 10, label: 'Needs you' })
        : t.unmerged ? `<span style="color:${t.unread ? 'var(--ac)' : 'var(--mu)'}">${Life.icon('idle', { size: 8, label: 'Work waiting to be merged' })}</span>`
        : t.agent ? `<span style="color:${t.unread ? 'var(--ac)' : 'var(--faint)'}">${Life.icon('done', { size: 6 })}</span>` : '';
      const row = `<button class="row ${depth ? 'sub' : ''} ${t.unread ? 'unread' : ''} look-${threadLook(t)}" style="--depth:${depth}" data-go="${threadAt(t)}"${depth ? ' title="A sub-thread of the one above"' : ''}>
        <span class="from"><span class="mark">${state}</span>${t.across ? `<span class="wstag" style="--tag:${accent(t.across.colour)}" title="${esc('Kept in ' + t.across.num + ' ' + t.across.name)}">${esc(t.across.num)}</span>` : ''}<span class="nm">${esc(t.from)}</span>${ctxBadge(t.context)}${countBadge(t.messages)}${projBadge(t.projections)}${artBadge(t.artefacts)}</span>
        <span class="text">${whyIcon(t)}${readyTag(t.reply_ready)}<span class="title">${esc(t.title)}</span>${bgTag(t)}<span class="preview">${esc(t.preview.replace(/[`*#]/g, ''))}</span></span>
        <span class="cond">${meta}</span><span class="time cond">${when(t.updated)}</span></button>`;
      /* it looks finished (its agent said so, or Tidy at night): an Archive button shows on hover, and Noctambulist's countdown (archive.js) */
      return archLine(t, row);
    }).join('')}</div>`;
  return groups.map(([label, items, hot, fold]) => fold
    ? `<details class="section alerts"${ALERTS_OPEN ? ' open' : ''}><summary class="label">${label} <span class="cond">${items.length}</span></summary>${items.map(one).join('')}</details>`
    : `<div class="section ${hot ? 'hot' : ''}"><div class="label">${label}</div>${items.map(one).join('')}</div>`).join('');
}
let ALERTS_OPEN = false;   /* the Alerts fold, kept open across refreshes once the owner opened it */
document.addEventListener('toggle', (e) => { if (e.target.matches && e.target.matches('details.alerts')) ALERTS_OPEN = e.target.open; }, true);
/* Mail's panels, by priority (mailprio.py): Zero sorts the recent mail by what it asks of the owner now, reading their goals
   of the week and the day and the backlog; what is older or not sorted yet is in Other. The first panel shows the threads
   and its mail, with the focus picked from every panel; each other panel shows only its mail. Every tab shows, with its
   unread count, Other once it holds something; the one picked is kept per workspace. */
const INBOX_PANELS = [['urgent_important', 'Urgent & important'], ['urgent', 'Urgent'], ['important', 'Important'], ['delegate', 'Delegate'], ['info', 'Information'], ['invoices', 'Invoices'], ['other', 'Other'], ['snoozed', 'Snoozed']];   /* Snoozed: mailtriage.js */
const panelKey = (wid) => `swim.prio.${wid}`;
const PANEL_FIRST = INBOX_PANELS[0][0];
/* How many of a panel's conversations the Home list shows, newest first: a page more at each Show more, back to one
   page on another panel. A mailbox holds thousands: all of them were megabytes asked for and drawn at each refresh. */
const MAIL_PAGE = 200, MAIL_SHOWN = {};
const MAIL_Q = {};   /* the search typed, per workspace */
const mailShown = (wid) => MAIL_SHOWN[wid] || MAIL_PAGE;
function panelOf(wid, panels) {
  const p = localStorage.getItem(panelKey(wid)) || PANEL_FIRST;
  return (panels || {})[p] ? p : PANEL_FIRST;
}
function panelTabs(panels, on) {
  if (!panels || !Object.values(panels).some((p) => p.count)) return '';
  return `<div class="panels" role="tablist">${INBOX_PANELS.filter(([p]) => !['other', 'snoozed'].includes(p) || (panels[p] || {}).count).map(([p, label]) => {
    const n = (panels[p] || {}).unread || 0;
    return `<button role="tab" aria-selected="${p === on}" class="${p === on ? 'on' : ''}" data-panel="${esc(p)}">${esc(label)}${n ? `<span class="cond">${n}</span>` : ''}</button>`;
  }).join('')}${window.mailFolderTabs ? mailFolderTabs() : ''}</div>`;   /* Sent and Drafts, apart (mailfolders.js) */
}
/* Home: the owner's list, and the people who wait on them. While today has goals (goallink.py), the threads that work
   toward one of them or one of the week's (`goal` on the row), whatever their state, and no other: a side quest
   (`side`) is in Threads only, even when it asks something. A day with no goals: what waits on the owner, as before.
   Mail from a person who waits, and the alerts, either way. */
function needsYou(threads, convs) {
  const list = threads.some((t) => t.goal || t.side);
  const html = inboxRows(threads.filter((t) => list ? t.goal : forYou(t)), convs.filter((c) => c.attn));
  const side = threads.filter((t) => t.side).length;
  const none = list ? `Nothing on your list here${side ? `. ${side} other thread${side === 1 ? ' is' : 's are'} in Threads` : ''}.` : 'Nothing waits on you. Every thread is in Threads, every mail in Messages.';
  return html.includes('class="section') ? html : `<div class="empty">${Life.icon('done', { size: 36, board: true })}<span>${none}</span></div>`;
}
/* Messages: the mail alone, by its panels. */
function panelMail(convs, on) {
  const rows = on === PANEL_FIRST ? convs.filter((c) => c.panel === PANEL_FIRST || c.focus || c.attn) : convs.filter((c) => c.panel === on).map((c) => ({ ...c, focus: '', attn: '' }));
  return rows.length ? inboxRows([], rows) : '<div class="empty"><span>No mail in this panel.</span></div>';
}
function panelRows(threads, convs, on) {
  if (on === PANEL_FIRST) return inboxRows(threads, convs.filter((c) => c.panel === PANEL_FIRST || c.focus || c.attn));
  return inboxRows([], convs.filter((c) => c.panel === on).map((c) => ({ ...c, focus: '', attn: '' })));
}
/* History: the workspace's changelog, read as an overview. A past day, week, month or year shows its digest, a few lines;
   a click opens what it was made of, down to the entries. An entry shows two lines, and a click opens its whole text. */
const histOpen = new Set();
const inlineMd = (s) => esc(s).replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
/* The past a reply looked into: history entries and digests, and the whole conversations it opened. */
function recalled(m) {
  const r = m.recalled || [];
  if (!r.length) return '';
  const link = (x) => x.thread ? `<a href="${base()}/t/${esc(x.thread)}" title="Open the thread">${esc(x.title)}</a>` : esc(x.title);
  const say = (kind, words) => { const xs = r.filter((x) => x.kind === kind); return xs.length ? `${words} ${xs.map(link).join(', ')}` : ''; };
  return `<div class="learned cond">${[say('history', 'Looked into the history:'), say('conversation', 'Read the past conversation')].filter(Boolean).join(' · ')}</div>`;
}
/* The skills a reply used (agents.used): a click reads its SKILL.md (sources.js). */
function skillsUsed(m) {
  const r = m.skills || [];
  if (!r.length) return '';
  const link = (x) => x.path ? `<a href="#" data-skill="${esc(x.path)}" title="Read this skill">${esc(x.name)}</a>` : `<span title="${esc(x.id)}">${esc(x.name)}</span>`;
  return `<div class="learned cond">Skill${r.length > 1 ? 's' : ''} used: ${r.map(link).join(', ')}</div>`;
}
function historyNode(n) {
  if (n.kind !== 'entry') {
    const inside = `<div class="in">${n.inside.map(historyNode).join('')}</div>`;
    if (!n.lines.length) return `<div class="hper"><div class="label">${esc(n.label)}</div>${inside}</div>`;   /* no digest yet: what is inside shows */
    return `<details class="hper" data-open="${esc(n.key)}" ${histOpen.has(n.key) ? 'open' : ''}>
      <summary><div class="label">${esc(n.label)}</div><ul>${n.lines.map((l) => `<li>${inlineMd(l)}</li>`).join('')}</ul></summary>${inside}</details>`;
  }
  if (n.state !== 'done') return `<div class="hist"><div class="two"><strong>${esc(n.title)}</strong></div>
      ${n.state === 'writing' ? `<div class="note" role="status">Writing what this thread decided and did.</div>`
        : `<div class="note">The entry was not written. ${esc(n.error || '')} <button class="link" data-history="${esc(n.thread)}">Try again</button></div>`}</div>`;
  return `<details class="hist" data-open="${esc(n.thread)}" ${histOpen.has(n.thread) ? 'open' : ''}>
      <summary title="${esc(n.title)}"><span class="two">${inlineMd(n.text.split('\n\n')[0])}</span><strong class="full">${esc(n.title)}</strong><span class="cond">${n.at ? when(n.at) : ''}</span></summary>
      <div class="body">${md(n.text)}<p><button class="link" data-go="${base()}/t/${n.thread}">Open the thread</button></p></div></details>`;
}
function historyRows(nodes) {
  if (!nodes.length) return `<div class="empty">${Life.icon('done', { size: 36, board: true })}<span>No history yet. Archiving a thread writes here what it decided and what it did.</span></div>`;
  return nodes.map(historyNode).join('');
}
/* A workspace's home page, in tabs: Home is what needs the owner (the projects, then For you and the alerts: threads that
   ask them something, people waiting on them, replies ready); Threads, every thread; Messages, the mail by its panels. */
const INBOX_VIEWS = ['dashboard', 'threads', 'messages', 'archived', 'history'];
async function inbox(fresh, given) {   /* given: the answers as last seen, drawn before asking again */
  const view = INBOX_VIEWS.includes(S.route.arg) ? S.route.arg : 'home';
  const wid = S.route.wid, arg = S.route.arg, dash = view === 'dashboard';
  const lists = dash || view === 'messages' ? null : view === 'history' ? `/ws/${wid}/history/overview` : `/ws/${wid}/threads${view === 'archived' ? '?archived=true' : ''}`;
  const mailed = ['home', 'messages', 'archived'].includes(view);
  const folder = view === 'messages' && !MAIL_Q[wid] && window.mailFolder ? mailFolder(wid) : '';   /* Sent or Drafts (mailfolders.js): the Inbox's status and counts alone */
  const panel = view === 'messages' || view === 'archived' ? localStorage.getItem(panelKey(wid)) || PANEL_FIRST : PANEL_FIRST;   /* Home asks the first panel: it holds the conversations that wait on the owner, from every panel */
  const box = mailed ? `/ws/${wid}/mail?${new URLSearchParams({ ...(view === 'archived' ? { archived: 'true' } : {}), panel, limit: folder ? 0 : mailShown(wid), ...(MAIL_Q[wid] ? { q: MAIL_Q[wid] } : {}) })}` : null;   /* the mailboxes' conversations that are let in (mail.js): the panel on screen, its newest first */
  if (fresh && !given && (lists || box) && [lists, box].every((u) => !u || keptAnswer(u))) {   /* been here: drawn at once as it was, then as it is */
    await inbox(true, [lists && keptAnswer(lists), box && keptAnswer(box)]);
    inbox(false).catch(() => {});
    return;
  }
  const [got, mailbox] = given || await Promise.all([lists && api(lists), box && api(box).catch(() => null)]);
  if (S.route.page !== 'inbox' || S.route.wid !== wid || S.route.arg !== arg) return;   /* the owner moved on while it loaded */
  if (wid === 'zero' && Array.isArray(got)) PULSE.far = [...new Set(got.filter((t) => t.across).map((t) => t.across.workspace))];   /* the projects whose changes move Zero's list (pulse.js) */
  if (fresh) {
    S.last = '';
    const tab = (v, label, key) => `<button class="${view === v ? 'on' : ''}" data-go="${base()}${v === 'home' ? '' : '/' + v}" data-layer="ctrl" data-key="${key}">${label}</button>`;
    const searched = !dash && view !== 'history', words = view === 'threads' ? 'Search threads' : view === 'messages' ? 'Search mail' : 'Search mail and threads';
    $('#main').innerHTML = `<div class="page" style="padding-left:10px">
      <div class="head" style="padding:0 14px 40px">
        <div class="inline" style="gap:28px">
          ${tab('dashboard', 'Dashboard', 'd')}${tab('home', 'Home', 'h')}${tab('threads', 'Threads', 'r')}${tab('messages', 'Messages', 'm')}${tab('archived', 'Archived', 'a')}${tab('history', 'History', 'y')}
        </div>
        <div class="inline"><span class="inline mailbar" id="mailbar"></span><button class="pill" data-go="${base()}/new" data-layer="ctrl" data-key="n">New thread</button></div>
      </div>${view === 'home' ? '<div id="projects"></div>' : ''}${dash ? '<div id="dash"></div>' : `${searched ? `<div class="msearch"><input id="msearch" type="search" placeholder="${words}" aria-label="${words}" value="${esc(MAIL_Q[wid] || '')}"></div>` : ''}<div id="list"></div>`}</div>`;
    const qi = $('#msearch'); let qt;
    if (qi) qi.oninput = () => { clearTimeout(qt); qt = setTimeout(() => { MAIL_Q[wid] = qi.value.trim(); delete MAIL_SHOWN[wid]; inbox(false); }, 200); };
    if (qi) qi.onkeydown = (e) => {   /* Enter: the mailbox's own search too (mailsearch.js) */
      if (e.key !== 'Enter' || view === 'threads' || typeof mailRemoteAsk !== 'function') return;
      clearTimeout(qt); MAIL_Q[wid] = qi.value.trim(); delete MAIL_SHOWN[wid]; mailRemoteAsk(wid, MAIL_Q[wid]);
    };
  }
  if (dash) return dashboard(fresh).catch(() => {});   /* dashboard.js */
  window.projectsDraw?.();   /* the workspace's projects, above its threads (projects.js) */
  const bar = view === 'home' || view === 'messages' ? mailBar(mailbox) : '';
  if ($('#mailbar') && $('#mailbar').dataset.html !== bar) { $('#mailbar').innerHTML = bar; $('#mailbar').dataset.html = bar; mailBarWire(); }
  const panels = (mailbox || {}).panels, on = (mailbox || {}).panel || panelOf(wid, panels);
  const convs = (mailbox || {}).conversations || [], threads = view === 'messages' ? [] : got || [];
  const more = view !== 'home' && (mailbox || {}).more ? `<button class="more mu" id="mailmore">Show ${Math.min(MAIL_PAGE, mailbox.more)} more of ${mailbox.more} older conversations</button>` : '';
  const q = (MAIL_Q[wid] || '').toLowerCase().split(/\s+/).filter(Boolean);   /* a search: every panel's mail and the threads, no tabs */
  const found = q.length && view !== 'history' && view !== 'dashboard';
  const hit = (t) => q.every((w) => `${t.title} ${t.preview || ''}`.toLowerCase().includes(w));
  const html = view === 'history' ? historyRows(got) : found
    ? (inboxRows(threads.filter(hit), view === 'threads' ? [] : convs.map((c) => ({ ...c, focus: '', attn: '' }))) || '<div class="empty"><span>Nothing matches.</span></div>') + more + (typeof mailRemoteRows === 'function' ? mailRemoteRows(wid, MAIL_Q[wid], mailbox, convs, view) : '')
    : view === 'home' ? needsYou(threads, convs)
    : view === 'threads' ? inboxRows(threads, [])
    : view === 'messages' && folder ? panelTabs(panels, '') + mailFolderList(wid, fresh)
    : view === 'messages' ? panelTabs(panels, on) + panelMail(convs, on) + more
    : panelTabs(panels, on) + panelRows(threads, convs, on) + more;
  if (html === S.last || !$('#list')) return;
  $('#list').innerHTML = html; S.last = html;
  if (found && typeof mailRemoteWire === 'function') mailRemoteWire(wid);
  window.mailTriageDrawn?.();   /* the selection's bar and the focus kept across a redraw (mailtriage.js) */
  document.querySelectorAll('#list [data-panel]').forEach((b) => {
    b.onclick = () => { localStorage.setItem(panelKey(wid), b.dataset.panel); delete MAIL_SHOWN[wid]; inbox(false); };
  });
  window.mailFolderWire?.(wid);
  if ($('#mailmore')) $('#mailmore').onclick = () => guard(async () => { MAIL_SHOWN[wid] = mailShown(wid) + MAIL_PAGE; await inbox(false); });
  document.querySelectorAll('#list details[data-open]').forEach((d) => {   /* what is open stays open when the list is drawn again */
    d.ontoggle = () => { histOpen[d.open ? 'add' : 'delete'](d.dataset.open); };
  });
  document.querySelectorAll('#list [data-tarchive]').forEach((b) => {
    b.onclick = () => guard(async () => {
      b.disabled = true;
      const one = got.find((t) => t.id === b.dataset.tarchive);
      try { if (await archiveThread(one.across ? one.across.workspace : wid, one)) await inbox(false); } finally { b.disabled = false; }
    });
  });
  document.querySelectorAll('#list [data-tkeep]').forEach((b) => {
    b.onclick = () => guard(async () => {
      b.disabled = true;
      const one = got.find((t) => t.id === b.dataset.tkeep);
      await keepThread(one.across ? one.across.workspace : wid, one.id); await inbox(false);
    });
  });
  document.querySelectorAll('[data-history]').forEach((b) => {
    b.onclick = () => guard(async () => { b.disabled = true; await api(`/ws/${wid}/threads/${b.dataset.history}/history`, 'POST'); await inbox(false); });
  });
}
