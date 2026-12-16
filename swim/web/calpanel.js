/* The Calendar panel (calendars.py): a week, Monday first, beside the agenda of what comes next. Three layers, each
   hidden with a click: the owner's connected calendars (Google, Outlook), Swim's own events, the backlog's due tasks. Zero shows every
   workspace's, each in its colour. The left columns give the hours in this computer's time zone, then in each zone
   the owner added (calendars.zones). Calendars: which calendars the workspace takes, whole, by rule or not at all;
   Rules: the calendar filters, and the cards a step proposed, added or dismissed with a comment.
   The service is the truth both ways: the week is read from Google or Outlook when shown, and what the owner does here
   is written there at once (calendars.create, change, delete): drag an event to move it, its bottom edge to lengthen it, click an
   empty hour to make one, or drag over the hours it takes (half an hour at a time), rename or delete it beside. Swim's own events move the same way, in Swim.
   Loaded before core.js, whose helpers it uses when a page is drawn. */
'use strict';

const CAL = { data: null, drawn: '', layers: { agent: true, ...JSON.parse(localStorage.getItem('cal:layers') || '{"google":true,"swim":true,"task":true}') },
  view: localStorage.getItem('cal:view') === 'agents' ? 'agents' : 'all', open: '', pick: null, timer: 0 };
const HOUR_PX = 44;
const calPath = (rest = '') => `/ws/${S.route.wid}/calendar${rest}`;
const calDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const calMonday = (d) => { const x = new Date(d); x.setHours(0, 0, 0, 0); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x; };
const calAdd = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
const calAt = (s) => new Date(s.length === 10 ? s + 'T00:00' : s);
const calTime = (d, zone) => d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false, ...(zone ? { timeZone: zone } : {}) });
const calZoneName = (zone) => { try { return new Intl.DateTimeFormat([], { timeZone: zone, timeZoneName: 'short' }).formatToParts(new Date()).find((p) => p.type === 'timeZoneName').value; } catch { return zone; } };
const calColour = (it) => (it.colour ? accent(it.colour) : 'var(--mu)');
const calWs = (id) => (S.workspaces || []).find((w) => w.id === id);

async function calendar(fresh = true) {
  const want = S.route.arg || calDay(calMonday(new Date()));
  const data = await api(calPath(`?start=${want}&days=7`));
  if (S.route.page !== 'calendar' || (S.route.arg || calDay(calMonday(new Date()))) !== want) return;   /* the owner moved on while it loaded */
  if (CAL.drag) return;   /* never redrawn under a drag */
  const asked = JSON.parse(sessionStorage.getItem('cal:open') || 'null');   /* a ring opened it (rings.js): the event on the right */
  if (asked) {
    sessionStorage.removeItem('cal:open');
    const it = data.items.find((x) => x.kind === 'google' && (x.id === asked.key || x.uid === asked.uid) && x.start === asked.start);
    if (it) { CAL.pick = it; CAL.make = null; fresh = true; }
  }
  const sig = JSON.stringify({ ...data, read: '' }), same = sig === CAL.drawn;
  CAL.data = data; CAL.drawn = sig;
  if (fresh || !same || !$('.calpage')) calDraw();   /* a refresh that changed nothing leaves the page as it is: a hover, a field typed in stay */
  clearTimeout(CAL.timer);
  if (data.fetching || data.suggesting) CAL.timer = setTimeout(() => S.route.page === 'calendar' && guard(() => calendar(false)), 4000);   /* fetched in the background: look again */
}

function calDraw() {
  const d = CAL.data, first = calAt(d.start), last = calAdd(first, 6), zero = S.route.wid === 'zero';
  const label = `${first.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })} – ${last.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })}`;
  const none = !d.accounts.length;
  const waiting = d.cards.length;
  const scroll = $('#calgrid')?.scrollTop;
  $('#main').innerHTML = `<div class="page calpage">
    <div class="head" style="padding-bottom:16px"><h1>Calendar</h1>
      <div class="inline">
        <button class="outline" data-cal="today">Today</button>
        <button class="icon calnav" data-cal="prev" aria-label="Previous week">‹</button><button class="icon calnav" data-cal="next" aria-label="Next week">›</button>
        <b class="callabel">${esc(label)}</b>
        ${d.fetching ? '<span class="mu">Reading the calendars…</span>' : d.accounts.length ? `<button class="mu calseen" data-cal="refresh" title="Read the calendars again now">Live · ${esc(calTime(new Date(d.read)))}</button>` : ''}
        ${(d.stale || []).length ? `<span class="calstale" title="${esc(d.stale.join(', '))}">No answer for ${d.stale.length} calendar${d.stale.length > 1 ? 's' : ''}: shown as last read</span>` : ''}
      </div>
      <div class="inline">
        <span class="calviews" role="group" aria-label="View">${[['all', 'Everything'], ['agents', 'Agents']].map(([k, l]) => `<button class="calayer ${CAL.view === k ? 'on' : ''}" data-view-cal="${k}" aria-pressed="${CAL.view === k}">${l}</button>`).join('')}</span>
        ${CAL.view === 'agents' ? '' : [['google', 'Connected'], ['swim', 'Swim'], ['agent', 'Agents'], ['task', 'Due']].map(([k, l]) => `<button class="calayer ${CAL.layers[k] ? 'on' : ''}" data-layer-cal="${k}" aria-pressed="${!!CAL.layers[k]}">${l}</button>`).join('')}
        ${CAL.view === 'agents' ? '' : `<button class="outline ${CAL.open === 'cals' ? 'on' : ''}" data-cal="cals" aria-expanded="${CAL.open === 'cals'}">Calendars</button>`}
        ${zero || CAL.view === 'agents' ? '' : `<button class="outline ${CAL.open === 'rules' ? 'on' : ''}" data-cal="rules" aria-expanded="${CAL.open === 'rules'}">Rules${waiting ? `<span class="cond calcount" title="Proposed, waiting for you">${waiting}</span>` : ''}</button>`}
      </div></div>
    ${CAL.open === 'cals' ? calCalendars(none) : ''}
    ${CAL.open === 'rules' ? calRules() : ''}
    ${CAL.view === 'agents' ? `<div class="note">${zero ? 'What every agent of every workspace is set to do, and when it last ran.' : 'What this workspace\'s agents are set to do, and when it last ran.'}${calShown().length ? '' : ' Nothing this week.'}</div>` : ''}
    ${none && CAL.open !== 'cals' && CAL.view !== 'agents' ? `<div class="note calnone">${zero ? 'No calendar is connected. Connect Google Calendar or Outlook in Settings, under Apps.' : 'No calendar account (Google Calendar, Outlook) is ticked for this workspace: tick one under <button class="link" data-go="' + base() + '/admin/access">Preferences, Access</button>, then pick its calendars here.'}</div>` : ''}
    <div class="calbody"><div class="calweek">${calWeek(first)}</div><aside class="calagenda">${CAL.make ? calNew() : CAL.pick ? calDetail(CAL.pick) : calAgenda()}</aside></div></div>`;
  const g = $('#calgrid');
  if (g) g.scrollTop = scroll ?? 7 * HOUR_PX;
  calBind();
}

/* ---------------------------------------------------------------- the week */
/* an agent's event is its own layer, and the whole of the Agents view */
const calKind = (it) => (it.kind === 'swim' && it.owner === 'agent' ? 'agent' : it.kind);
function calShown() { return CAL.data.items.filter((it) => (CAL.view === 'agents' ? calKind(it) === 'agent' : CAL.layers[calKind(it)])); }
function calRan(it) {
  if (!it.ran) return 'never ran yet';
  const d = new Date(it.ran);
  return `last ran ${d.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })}, ${calTime(d)}`;
}

function calWeek(first) {
  const days = [...Array(7)].map((_, i) => calAdd(first, i)), zones = ['', ...CAL.data.zones], today = calDay(new Date());
  const items = calShown();
  const top = (day) => items.filter((it) => (it.allday || it.often) && calDay(calAt(it.start)) <= day && day <= calDay(calAt(it.allday && it.end > it.start ? calAdd(calAt(it.end), it.kind === 'google' ? -1 : 0) : calAt(it.start))));
  const gut = zones.length * 52;
  const head = `<div class="calhead" style="grid-template-columns:${gut}px repeat(7,minmax(0,1fr))">
    <div class="calzones">${zones.map((z) => `<span title="${esc(z || Intl.DateTimeFormat().resolvedOptions().timeZone)}">${esc(z ? calZoneName(z) : calZoneName(Intl.DateTimeFormat().resolvedOptions().timeZone))}</span>`).join('')}</div>
    ${days.map((d) => { const k = calDay(d); return `<div class="calday ${k === today ? 'today' : ''}"><span class="mu">${d.toLocaleDateString(undefined, { weekday: 'short' })}</span> <b>${d.getDate()}</b></div>`; }).join('')}
    <div class="calzones calallday mu">All day</div>
    ${days.map((d) => `<div class="caltop">${top(calDay(d)).map((it) => calChip(it)).join('')}</div>`).join('')}</div>`;
  const hours = [...Array(24)].map((_, h) => h);
  const gutter = zones.map((z) => `<div class="calgut">${hours.map((h) => { const at = new Date(first); at.setHours(h, 0, 0, 0); return `<span style="top:${h * HOUR_PX}px">${h ? esc(calTime(at, z || undefined)) : ''}</span>`; }).join('')}</div>`).join('');
  const cols = days.map((d) => {
    const k = calDay(d), timed = calLay(items.filter((it) => !it.allday && !it.often && calDay(calAt(it.start)) === k));
    const now = new Date(), line = k === today ? `<i class="calnow" style="top:${(now.getHours() + now.getMinutes() / 60) * HOUR_PX}px"></i>` : '';
    const make = CAL.make && CAL.make.day === k ? calGhost(CAL.make.s, CAL.make.e) : '';
    return `<div class="calcol ${k === today ? 'today' : ''}" data-day="${k}">${timed.map(calBlock).join('')}${make}${line}</div>`;
  }).join('');
  return `${head}<div class="calgrid" id="calgrid"><div class="calinner" style="grid-template-columns:${gut}px repeat(7,minmax(0,1fr));height:${24 * HOUR_PX}px"><div class="calguts">${gutter}</div>${cols}</div></div>`;
}

/* Events of one day that overlap share the width: each goes in the first lane free, a group as wide as its lanes. */
function calLay(list) {
  const ev = list.map((it) => { const s = calAt(it.start), e = it.end ? calAt(it.end) : new Date(s.getTime() + 30 * 60000);
    return { it, s: s.getHours() * 60 + s.getMinutes(), e: Math.max(s.getHours() * 60 + s.getMinutes() + 20, calDay(e) === calDay(s) ? e.getHours() * 60 + e.getMinutes() : 24 * 60) }; })
    .sort((a, b) => a.s - b.s || b.e - a.e);
  let group = [], lanes = [], end = -1;
  const flush = () => { group.forEach((g) => { g.n = lanes.length; }); group = []; lanes = []; };
  for (const x of ev) {
    if (x.s >= end) { flush(); end = -1; }
    let lane = lanes.findIndex((l) => l <= x.s);
    if (lane < 0) { lane = lanes.length; lanes.push(0); }
    lanes[lane] = x.e; x.lane = lane; group.push(x); end = Math.max(end, x.e);
  }
  flush();
  return ev;
}

/* 'past' (half faded) once an event has ended, a day before today for all-day items; 'now' while it runs. */
function calWhen(it) {
  const n = new Date(), s = calAt(it.start);
  if (it.allday || it.start.length === 10 || it.kind === 'task') return calDay(s) < calDay(n) ? 'past' : '';
  const e = it.end ? calAt(it.end) : new Date(s.getTime() + 30 * 60000);
  return e <= n ? 'past' : s <= n ? 'now' : '';
}
const calMovable = (it) => (it.kind === 'google' && it.write) || it.kind === 'swim';
function calBlock(x) {
  const it = x.it, h = Math.max(18, (x.e - x.s) / 60 * HOUR_PX - 2), short = h < 34, mv = calMovable(it) && !it.often;
  return `<button class="calev ${it.kind} ${it.declined ? 'declined' : ''} ${it.done ? 'done' : ''} ${calWhen(it)}" data-pick="${esc(it.id)}" data-occ="${esc(it.occurrence || '')}" ${mv ? `data-drag="1" data-s="${x.s}" data-e="${x.e}"` : ''}
    style="top:${x.s / 60 * HOUR_PX}px;height:${h}px;left:calc(${x.lane / x.n * 100}% + 1px);width:calc(${100 / x.n}% - 3px);--c:${calColour(it)}" title="${esc(it.title)}">
    <b>${esc(it.title)}</b>${short ? '' : `<span>${esc(calTime(calAt(it.start)))}${it.end ? '–' + esc(calTime(calAt(it.end))) : ''}${calKind(it) === 'agent' ? ' · ' + esc(it.who || 'agent') : ''}</span>`}${mv ? '<i class="calgrip" aria-hidden="true"></i>' : ''}</button>`;
}

function calChip(it) {
  return `<button class="calchip ${it.kind} ${it.done ? 'done' : ''} ${calWhen(it)}" data-pick="${esc(it.id)}" data-occ="${esc(it.occurrence || '')}" style="--c:${calColour(it)}" title="${esc(it.title)}${it.often ? ' · ' + esc(it.often) : ''}">
    ${it.kind === 'task' ? '<i class="calbox"></i>' : ''}${esc(it.title)}${it.often ? ` <span class="mu">${esc(it.often.split(',')[0])}</span>` : ''}</button>`;
}

/* ---------------------------------------------------------------- the agenda */
function calAgenda() {
  const now = new Date(), items = calShown().filter((it) => (it.allday || it.often ? calDay(calAt(it.start)) >= calDay(now) : (it.end ? calAt(it.end) : calAt(it.start)) >= now) && !it.done);
  if (!items.length) return '<h2>Next</h2><div class="mu">Nothing more this week.</div>';
  const by = {};
  items.slice(0, 60).forEach((it) => (by[calDay(calAt(it.start))] ||= []).push(it));
  return `<h2>Next</h2>${Object.entries(by).map(([day, list]) => `<div class="calagday"><div class="mu">${day === calDay(now) ? 'Today' : esc(calAt(day).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'short' }))}</div>
    ${list.map((it) => `<button class="calag" data-pick="${esc(it.id)}" data-occ="${esc(it.occurrence || '')}" style="--c:${calColour(it)}"><span class="mu">${it.allday || it.often ? (it.kind === 'task' ? 'Due' : 'All day') : esc(calTime(calAt(it.start)))}</span><b>${esc(it.title)}</b></button>`).join('')}</div>`).join('')}`;
}

function calDetail(it) {
  const w = calWs(it.workspace), zero = S.route.wid === 'zero';
  const whenText = it.allday || it.often ? calAt(it.start).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })
    : `${calAt(it.start).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}, ${calTime(calAt(it.start))}${it.end ? ' – ' + calTime(calAt(it.end)) : ''}`;
  const rule = it.by && (CAL.data.filters || []).find((f) => f.id === it.by);
  const thread = it.thread ? `<button class="outline" data-go="#/w/${esc(it.workspace)}/t/${esc(it.thread)}">Open the thread</button>` : '';
  return `<div class="caldetail" style="--c:${calColour(it)}">
    <button class="icon calclose" data-cal="close" aria-label="Close">×</button>
    <h2>${esc(it.title)}</h2>
    <div class="mu">${esc(whenText)}${it.often ? ` · ${esc(it.often)}` : ''}</div>
    ${zero && w ? `<div><span class="caldot"></span>${esc(w.name)}</div>` : ''}
    ${it.kind === 'google' ? `<div class="mu">${esc(it.cal)}${it.declined ? ' · declined' : ''}${rule ? ` · by the rule ${esc(rule.title)}` : ''}</div>` : ''}
    ${it.kind === 'swim' ? `<div class="mu">Swim's calendar · ${it.owner === 'agent' ? `run by ${esc(it.who || it.agent || 'the agent')} · ${esc(calRan(it))}` : 'for you'}${it.says ? ' · ' + esc(it.says) : it.repeats ? ' · repeats' : ''}</div>` : ''}
    ${it.kind === 'task' ? '<div class="mu">Backlog task due this day</div>' : ''}
    ${it.where ? `<div>${/^https?:\/\//.test(it.where) ? `<a href="${esc(it.where)}" target="_blank" rel="noopener">${esc(it.where)}</a>` : esc(it.where)}</div>` : ''}
    ${(it.guests || []).length ? `<div class="mu">With ${esc(it.guests.join(', '))}</div>` : ''}
    ${it.description || it.note ? `<div class="calnote">${esc(it.description || it.note)}</div>` : ''}
    ${calMovable(it) && !it.often ? `<form class="inline calrename" id="calrename"><input class="field" id="caltitle" value="${esc(it.title)}" aria-label="Title"><button class="outline">Rename</button></form>` : ''}
    ${it.kind === 'google' && !it.write ? `<div class="mu">Read-only: ${esc(it.service || 'Google')} lets you see this calendar, not change it.</div>` : ''}
    <div class="inline">${calMovable(it) && !it.often ? '<button class="outline adv" data-cal="delete">Delete</button>' : ''}${it.meet ? `<a class="pill" href="${esc(it.meet)}" target="_blank" rel="noopener">Join</a>` : ''}${it.link ? `<a class="outline" href="${esc(it.link)}" target="_blank" rel="noopener">Open in ${esc(it.service || 'Google')}</a>` : ''}${thread}
      ${it.kind === 'task' ? `<button class="outline" data-go="#/w/${esc(it.workspace)}/tasks/${esc(it.id)}">Open the task</button>` : ''}</div></div>`;
}

/* ---------------------------------------------------------------- calendars and zones */
function calCalendars(none) {
  const zero = S.route.wid === 'zero', modes = zero ? [['all', 'Show'], ['off', 'Hide']] : [['all', 'Whole'], ['rules', 'By rules'], ['off', 'Off']];
  return `<section class="stack calset"><h2>Calendars</h2>
    ${none ? `<div class="note">${zero ? 'No calendar is connected: connect Google Calendar or Outlook in Settings, under Apps.' : `No calendar account (Google Calendar, Outlook) is ticked for this workspace: tick one under <button class="link" data-go="${base()}/admin/access">Preferences, Access</button>.`}</div>` : ''}
    ${CAL.data.accounts.map((a) => `<div class="calacc"><div class="mu">${esc(a.label)}${a.calendars.length ? '' : ' · not read yet'}</div>
      ${a.calendars.map((c) => `<div class="line"><span class="caldot" style="background:${esc(c.colour || 'var(--mu)')}"></span><span class="on" style="flex-grow:2">${esc(c.name)}</span>
        <span class="calmodes">${modes.map(([m, l]) => `<button class="${c.mode === m ? 'on' : ''}" data-mode="${m}" data-acc="${esc(a.id)}" data-calid="${esc(c.id)}">${l}</button>`).join('')}</span></div>`).join('')}</div>`).join('')}
    <div class="note">${zero ? 'Zero shows every calendar of every account: hide the ones you never need.' : '<b>Whole</b> shows every event of the calendar. <b>By rules</b> shows only the events a rule catches: Swim proposes rules from the events about this workspace, under Rules.'}</div>
    <h2>Time zones</h2>
    <div class="inline">${CAL.data.zones.map((z, i) => `<span class="calzone">${esc(z)} <button class="icon" data-unzone="${i}" aria-label="Remove ${esc(z)}">×</button></span>`).join('')}
      <form class="inline" id="calzone"><input class="field" id="calzonein" placeholder="Europe/Paris" aria-label="Time zone" list="calzonelist"><datalist id="calzonelist">${(Intl.supportedValuesOf ? Intl.supportedValuesOf('timeZone') : []).map((z) => `<option value="${esc(z)}">`).join('')}</datalist><button class="outline">Add</button></form></div>
    <div class="note">Each zone adds a column of hours beside this computer's, on every calendar.</div></section>`;
}

/* ---------------------------------------------------------------- rules */
const calCond = (c) => `${c.field} ${c.op.replace('_', ' ')} “${c.value}”`;
function calRules() {
  const d = CAL.data, joint = (f) => f.conditions.map(calCond).join(f.match === 'any' ? ' or ' : ' and ');
  const ruled = d.accounts.some((a) => a.calendars.some((c) => c.mode === 'rules'));
  return `<section class="stack calset"><h2>Proposed rules</h2>
    ${d.need ? `<div class="note calneed">${esc(d.need)} <span class="mu">Say it in this workspace's project.md, or in a thread.</span></div>` : ''}
    ${d.cards.map((c) => `<div class="calcard"><b>${esc(c.title)}</b><div class="mu">${esc(joint(c))}</div>
      ${c.why ? `<div>${esc(c.why)}</div>` : ''}
      <div class="mu">Catches ${c.matches} event${c.matches === 1 ? '' : 's'}: ${esc([...c.events, ...c.also].slice(0, 6).join(' · '))}</div>
      <div class="inline"><button class="pill" data-card="${esc(c.id)}" data-do="add">Add</button><input class="field" data-note="${esc(c.id)}" placeholder="Why not? (optional)" aria-label="Comment"><button class="outline" data-card="${esc(c.id)}" data-do="dismiss">Dismiss</button></div></div>`).join('') || `<div class="mu">${d.suggesting ? 'Reading the events…' : ruled ? 'No proposal waiting.' : 'Set a calendar to By rules, under Calendars: Swim then proposes rules from its events.'}</div>`}
    ${ruled ? `<div class="inline"><button class="outline" data-cal="suggest" ${d.suggesting ? 'disabled' : ''}>${d.suggesting ? 'Proposing…' : 'Propose rules now'}</button><span class="note">Swim also looks once a day.</span></div>` : ''}
    <h2>Rules</h2>
    ${d.filters.map((f) => `<div class="line"><span class="on" style="flex-grow:1">${esc(f.title)}</span><span class="mu" style="flex-grow:3">${esc(joint(f))}</span>
      <button class="fix" data-rule="${esc(f.id)}" data-on="${f.on ? '0' : '1'}">${f.on ? 'Turn off' : 'Turn on'}</button><button class="fix adv" data-unrule="${esc(f.id)}">Remove</button></div>`).join('') || '<div class="mu">None yet.</div>'}</section>`;
}

/* ---------------------------------------------------------------- writing to Google or Outlook */
const calLocal = (day, min) => `${day}T${String(Math.floor(min / 60)).padStart(2, '0')}:${String(min % 60).padStart(2, '0')}`;
const calMin = (s) => { const d = calAt(s); return d.getHours() * 60 + d.getMinutes(); };
/* the calendars an event can be made on: shown here, and that their service lets the owner write to */
const calTargets = () => CAL.data.accounts.flatMap((a) => a.calendars.filter((c) => c.mode !== 'off' && c.write !== false).map((c) => ({ account: a.id, calendar: c.id, label: `${c.name} · ${a.label}`, primary: c.primary })));
const calHm = (min) => `${String(Math.floor(min / 60) % 24).padStart(2, '0')}:${String(min % 60).padStart(2, '0')}`;
/* the half hour a height in a day's column falls in, and the span from the half hour a drag started in to the one it is in */
const calSlot = (y) => Math.max(0, Math.min(23 * 60 + 30, Math.floor(y / HOUR_PX * 2) * 30));
const calSpan = (a, b) => ({ s: Math.min(a, b), e: Math.max(a, b) + 30 });
/* the event being made, drawn where it will go */
const calGhostStyle = (s, e) => `top:${s / 60 * HOUR_PX}px;height:${(e - s) / 60 * HOUR_PX - 2}px`;
const calGhost = (s, e) => `<i class="calghost" style="${calGhostStyle(s, e)}"><span>${calHm(s)}–${calHm(e)}</span></i>`;
function calNew() {
  const m = CAL.make, t = calTargets(), last = localStorage.getItem('cal:target');
  const at = calAt(m.day).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' });
  if (!t.length) return `<div class="caldetail"><button class="icon calclose" data-cal="close" aria-label="Close">×</button><h2>New event</h2><div class="mu">No calendar here can be written to: set one to Whole under Calendars.</div></div>`;
  const pick = t.find((x) => `${x.account}|${x.calendar}` === last) || t.find((x) => x.primary) || t[0];
  return `<form class="caldetail calnew" id="calnew"><button type="button" class="icon calclose" data-cal="close" aria-label="Close">×</button>
    <h2>New event</h2><div class="mu">${esc(at)}</div>
    <input class="field" id="calnt" placeholder="Title" aria-label="Title" required>
    <div class="inline"><input class="field" type="time" id="calns" value="${calHm(m.s)}" aria-label="Starts"><span class="mu">to</span><input class="field" type="time" id="calne" value="${calHm(m.e)}" aria-label="Ends"></div>
    <select class="field" id="calnc" aria-label="Calendar">${t.map((x) => `<option value="${esc(x.account + '|' + x.calendar)}" ${x === pick ? 'selected' : ''}>${esc(x.label)}</option>`).join('')}</select>
    <div class="inline"><button class="pill">Add to calendar</button><span class="mu">Nobody is invited.</span></div></form>`;
}
/* Google tells the guests only when the owner says so, as Google itself asks. Outlook tells them of a change by itself,
   so only a deletion asks there (a meeting cancelled, its guests told, or only deleted) */
const calNotify = (it, what, deleting = false) => (it.kind === 'google' && it.guestcount && (deleting || it.service !== 'Outlook') ? confirm(`${what} Send an update to the ${it.guestcount} guest${it.guestcount > 1 ? 's' : ''}? (Cancel: change it without telling them)`) : false);
async function calChange(it, fields, what = 'This event changes.') {
  if (it.kind === 'google') await api(calPath(`/events/${encodeURIComponent(it.eid)}`), 'PATCH', { account: it.account, calendar: it.calendar, fields, notify: calNotify(it, what) });
  else await api(`/ws/${it.workspace}/records/event/${it.id}`, 'PATCH', { fields: { ...fields, ...('end' in fields ? { end: fields.end || null } : {}) }, ...(it.repeats ? { scope: 'this', occurrence: it.occurrence } : {}) });
}
async function calRemove(it) {
  if (!confirm(`Delete “${it.title}”${it.kind === 'google' ? ` from ${it.service || 'Google'}` : ''}?`)) return false;
  if (it.kind === 'google') await api(calPath(`/events/${encodeURIComponent(it.eid)}?account=${encodeURIComponent(it.account)}&calendar=${encodeURIComponent(it.calendar)}&notify=${calNotify(it, 'It is deleted.', true)}`), 'DELETE');
  else await api(`/ws/${it.workspace}/records/event/${it.id}${it.repeats ? `?scope=this&occurrence=${encodeURIComponent(it.occurrence)}` : ''}`, 'DELETE');
  return true;
}
/* Drag an event to move it (to another day too), its bottom edge to lengthen it; a quarter of an hour at a time. */
function calDrag(ev, b) {
  const it = CAL.data.items.find((x) => x.id === b.dataset.pick && (x.occurrence || '') === b.dataset.occ);
  if (!it) return;
  const grip = ev.target.classList.contains('calgrip'), y0 = ev.clientY, s0 = +b.dataset.s, e0 = +b.dataset.e;
  const col0 = b.closest('.calcol'), top0 = b.offsetTop, h0 = b.offsetHeight;
  let moved = false, day = col0.dataset.day, ds = 0;
  CAL.drag = true;
  b.setPointerCapture(ev.pointerId);
  const move = (e) => {
    const dy = e.clientY - y0;
    if (!moved && Math.abs(dy) < 4 && Math.abs(e.clientX - ev.clientX) < 4) return;
    moved = true; b.classList.add('dragging');
    ds = Math.round(dy / HOUR_PX * 4) * 15;
    if (grip) { b.style.height = `${Math.max(HOUR_PX / 4, h0 + ds / 60 * HOUR_PX)}px`; return; }
    ds = Math.max(-s0, Math.min(24 * 60 - 15 - s0, ds));
    b.style.top = `${top0 + ds / 60 * HOUR_PX}px`;
    const col = document.elementsFromPoint(e.clientX, e.clientY).map((x) => x.closest?.('.calcol')).find(Boolean);
    if (col) { day = col.dataset.day; b.style.transform = `translateX(${col.getBoundingClientRect().left - col0.getBoundingClientRect().left}px)`; }
  };
  const up = () => {
    b.removeEventListener('pointermove', move); b.removeEventListener('pointerup', up);
    setTimeout(() => { CAL.drag = false; }, 0);
    if (!moved) return;
    b.dataset.dragged = '1';
    const start = grip ? calLocal(calDay(calAt(it.start)), s0) : calLocal(day, s0 + ds);
    const len = grip ? Math.max(15, e0 - s0 + ds) : e0 - s0, endMin = (grip ? s0 : s0 + ds) + len;
    const end = endMin >= 24 * 60 ? calLocal(calDay(calAdd(calAt(grip ? calDay(calAt(it.start)) : day), 1)), endMin - 24 * 60) : calLocal(grip ? calDay(calAt(it.start)) : day, endMin);
    guard(async () => { try { await calChange(it, { start, end }, grip ? 'This event gets longer or shorter.' : 'This event moves.'); } finally { await calendar(); } });
  };
  b.addEventListener('pointermove', move); b.addEventListener('pointerup', up);
}

/* Drag over the empty hours of a day to say when a new event starts and ends, half an hour at a time, as in Google
   Calendar. The form opens when the button is let go. A touch scrolls the week instead: there, a tap makes one. */
function calSelect(ev, c) {
  const y = (e) => e.clientY - c.getBoundingClientRect().top, a = calSlot(y(ev));
  let span = calSpan(a, a), moved = false, ghost = null;
  CAL.drag = true;
  c.setPointerCapture(ev.pointerId);
  const move = (e) => {
    const b = calSlot(y(e));
    if (!moved && b === a) return;
    moved = true; span = calSpan(a, b);
    if (!ghost) { c.insertAdjacentHTML('beforeend', calGhost(span.s, span.e)); ghost = c.lastElementChild; $('#main').querySelectorAll('.calghost').forEach((g) => { if (g !== ghost) g.remove(); }); }
    ghost.style.cssText = calGhostStyle(span.s, span.e); ghost.firstElementChild.textContent = `${calHm(span.s)}–${calHm(span.e)}`;
  };
  const end = (e) => {
    c.removeEventListener('pointermove', move); c.removeEventListener('pointerup', end); c.removeEventListener('pointercancel', end);
    setTimeout(() => { CAL.drag = false; }, 0);
    if (!moved) return;   /* a click: the hour clicked, below */
    if (e.type === 'pointercancel') { ghost.remove(); return; }
    CAL.selected = Date.now();
    CAL.make = { day: c.dataset.day, ...span }; CAL.pick = null; calDraw();
    $('#calnt')?.focus();
  };
  c.addEventListener('pointermove', move); c.addEventListener('pointerup', end); c.addEventListener('pointercancel', end);
}

/* ---------------------------------------------------------------- clicks */
function calBind() {
  const m = $('#main'), d = CAL.data;
  m.querySelectorAll('[data-cal]').forEach((b) => { b.onclick = () => guard(async () => {
    const k = b.dataset.cal, first = calAt(d.start);
    if (k === 'prev' || k === 'next') return go(`${base()}/calendar/${calDay(calAdd(first, k === 'prev' ? -7 : 7))}`);
    if (k === 'today') return S.route.arg ? go(`${base()}/calendar`) : calendar();
    if (k === 'cals' || k === 'rules') { CAL.open = CAL.open === k ? '' : k; return calDraw(); }
    if (k === 'close') { CAL.pick = null; CAL.make = null; return calDraw(); }
    if (k === 'delete') { if (await calRemove(CAL.pick)) { CAL.pick = null; await calendar(); } return; }
    if (k === 'refresh') { await api(calPath('/refresh'), 'POST'); return calendar(); }
    if (k === 'suggest') { await api(calPath('/suggest'), 'POST'); d.suggesting = true; calDraw(); return calendar(); }
  }); });
  m.querySelectorAll('[data-view-cal]').forEach((b) => { b.onclick = () => {
    CAL.view = b.dataset.viewCal; CAL.open = ''; localStorage.setItem('cal:view', CAL.view); calDraw();
  }; });
  m.querySelectorAll('[data-layer-cal]').forEach((b) => { b.onclick = () => {
    CAL.layers[b.dataset.layerCal] = !CAL.layers[b.dataset.layerCal];
    localStorage.setItem('cal:layers', JSON.stringify(CAL.layers)); calDraw();
  }; });
  m.querySelectorAll('[data-drag]').forEach((b) => { b.onpointerdown = (e) => { if (e.button === 0) calDrag(e, b); }; });
  m.querySelectorAll('.calcol').forEach((c) => {
    c.onpointerdown = (e) => { if (e.button === 0 && e.target === c && e.pointerType !== 'touch') calSelect(e, c); };
    c.onclick = (e) => {   /* an empty hour: a new event there, an hour long */
      if (Date.now() - (CAL.selected || 0) < 400) return;   /* the end of a drag is not a click, whichever column the redraw put under it */
      if (e.target !== c) return;
      const s = calSlot(e.offsetY);
      CAL.make = { day: c.dataset.day, s, e: Math.min(s + 60, 24 * 60) }; CAL.pick = null; calDraw();
      $('#calnt')?.focus();
    };
  });
  const nf = $('#calnew');
  if (nf) nf.onsubmit = (e) => { e.preventDefault(); guard(async () => {
    const [account, cal] = $('#calnc').value.split('|'), day = CAL.make.day, s = $('#calns').value, en = $('#calne').value;
    localStorage.setItem('cal:target', $('#calnc').value);
    const end = en > s ? `${day}T${en}` : `${calDay(calAdd(calAt(day), 1))}T${en}`;
    await api(calPath('/events'), 'POST', { account, calendar: cal, title: $('#calnt').value, start: `${day}T${s}`, end });
    CAL.make = null; await calendar();
  }); };
  const rn = $('#calrename');
  if (rn) rn.onsubmit = (e) => { e.preventDefault(); guard(async () => { await calChange(CAL.pick, { title: $('#caltitle').value }, 'It is renamed.'); CAL.pick = null; await calendar(); }); };
  m.querySelectorAll('[data-pick]').forEach((b) => { b.onclick = () => {
    if (b.dataset.dragged) { delete b.dataset.dragged; return; }   /* the end of a drag is not a click */
    CAL.pick = d.items.find((it) => it.id === b.dataset.pick && (it.occurrence || '') === b.dataset.occ) || null; CAL.make = null; calDraw();
  }; });
  m.querySelectorAll('[data-mode]').forEach((b) => { b.onclick = () => guard(async () => {
    await api(calPath('/mode'), 'PUT', { account: b.dataset.acc, calendar: b.dataset.calid, mode: b.dataset.mode });
    await calendar();
  }); });
  m.querySelectorAll('[data-card]').forEach((b) => { b.onclick = () => guard(async () => {
    const note = m.querySelector(`[data-note="${CSS.escape(b.dataset.card)}"]`)?.value || '';
    await api(calPath(`/cards/${b.dataset.card}`), 'POST', { do: b.dataset.do, note });
    await calendar();
  }); });
  m.querySelectorAll('[data-rule]').forEach((b) => { b.onclick = () => guard(async () => {
    await api(`/ws/${S.route.wid}/records/calfilter/${b.dataset.rule}`, 'PATCH', { fields: { on: b.dataset.on === '1' } });
    await calendar();
  }); });
  m.querySelectorAll('[data-unrule]').forEach((b) => { b.onclick = () => guard(async () => {
    if (!confirm('Remove this rule? The events it lets in leave the calendar.')) return;
    await api(`/ws/${S.route.wid}/records/calfilter/${b.dataset.unrule}`, 'DELETE');
    await calendar();
  }); });
  const zones = (list) => guard(async () => { await api('/calendar/zones', 'PUT', { zones: list }); await calendar(); });
  m.querySelectorAll('[data-unzone]').forEach((b) => { b.onclick = () => zones(d.zones.filter((_, i) => i !== +b.dataset.unzone)); });
  const f = $('#calzone');
  if (f) f.onsubmit = (e) => { e.preventDefault(); const z = $('#calzonein').value.trim(); if (z) zones([...d.zones, z]); };
}
