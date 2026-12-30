/* storybook/pages.js: the storybook's screens outside a thread: the bar and the rail, the Inbox, a mail, the calendar, Knowledge,
   Preferences, My day and the projector, each drawn by the page function that draws it in the app, on made-up data.
   A page function asks the server and writes into #main: here `api` answers from SB_FIX below, and each page is drawn
   into its story's box, given the id `main` while it draws (`sbPage`). A story's id is `screen-<name>`: never one of the
   app's own ids (#projector), whose styles it would take. Loaded before storybook.js, which calls
   `screens()` for the stories and `sbScreens()` once they are on the page. */
'use strict';

const sbAgo = (min) => new Date(Date.now() - min * 60000).toISOString();
const sbDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const sbMonday = () => { const x = new Date(); x.setHours(0, 0, 0, 0); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x; };
const sbAt = (dayOffset, hm) => { const d = sbMonday(); d.setDate(d.getDate() + dayOffset); return hm ? `${sbDay(d)}T${hm}` : sbDay(d); };

/* The workspaces of the rail: a few made-up ones in the bank's colours, one at work, one asking, one with focus. */
const SB_WORKSPACES = [
  { id: 'demo', name: 'Demo', agent_name: 'Main', colour: '#2EC4B6', num: '01', path: '~/code/demo', panels: ['tasks', 'calendar'], unread: 2, unread_mail: 3, focus: 2 },
  { id: 'zero', name: 'Zero', agent_name: 'Zero', colour: null, num: '00', path: '~/.swim/zero', unread: 1 },
  { id: 'atelier', name: 'Atelier', agent_name: 'Ately', colour: '#F72585', num: '02', path: '~/code/atelier', working: 1 },
  { id: 'orchard', name: 'Orchard', agent_name: 'Orchy', colour: '#F6AE2D', num: '03', path: '~/code/orchard', asking: 1 },
  { id: 'harbor', name: 'Harbor', agent_name: 'Harby', colour: '#7209B7', num: '04', path: '~/code/harbor', unread: 4 },
  { id: 'site', name: 'Site', colour: '#2EC4B6', num: '1a', path: '~/code/demo', under: 'demo', open: 2, latest: sbAgo(30) },
];

const SB_THREADS = [
  { id: 't1', title: 'Pricing page for the launch', from: 'Main', preview: 'Two ways to cap the free tier: which one do we keep?', updated: sbAgo(12), unread: true, needs_you: true, why: 'reply', messages: 14, context: { used: 62000, window: 200000 }, projections: 2, artefacts: 1, goal: 'Launch the site' },
  { id: 't2', title: 'Deploy the API', from: 'Main', preview: 'Running the migrations', updated: sbAgo(2), running: true, activity: 'Running the tests', messages: 6 },
  { id: 't3', title: 'Clean up the old branches', from: 'Main', preview: 'It wants to delete four branches', updated: sbAgo(20), approval: 'Bash', messages: 4 },
  { id: 't4', title: 'Onboarding emails', from: 'Main', preview: 'The three emails are written and saved as drafts.', updated: sbAgo(90), tasks_done: 3, tasks_total: 3, suggest_archive: 'The emails are drafted.', agent: true, messages: 9 },
  { id: 't5', title: 'Second email: the follow-up', from: 'Main', preview: 'Shorter, with the link first.', updated: sbAgo(80), parent: 't4', messages: 3, agent: true },
  { id: 't6', title: 'Research: where to host', from: 'Main', preview: 'Three options compared, with what each costs a month.', updated: sbAgo(60 * 30), messages: 11, agent: true, unmerged: true },
];
const SB_CONVS = [
  { key: 'm1', from: 'Jane Park', subject: 'The contract, signed', snippet: 'Here it is, signed. Can we start Monday?', date: sbAgo(25), unread: true, count: 3, attn: 'you', focus: 'Waits on your answer', panel: 'urgent_important', why: 'contact' },
  { key: 'm2', from: 'Sam Lee', subject: 'Lunch next week?', snippet: 'Tuesday or Thursday works for me.', date: sbAgo(240), count: 1, panel: 'urgent_important', why: 'reply', draft: 't1' },
  { key: 'm3', from: 'Build bot', subject: 'Build failed for main', snippet: 'Step test failed after 2 minutes.', date: sbAgo(40), unread: true, count: 1, attn: 'alert', panel: 'urgent' },
  { key: 'm4', from: 'Build bot', subject: 'Build failed for main #212', snippet: 'Step test failed after 3 minutes.', date: sbAgo(70), count: 1, attn: 'alert', panel: 'urgent' },
  { key: 'm5', from: 'The Weekly', subject: 'Five tools for small teams', snippet: 'This week: notes, boards and a calendar that…', date: sbAgo(60 * 26), count: 1, panel: 'info' },
  { key: 'm6', from: 'Ana Ruiz', subject: 'Invoice 2026-114', snippet: 'Please find the invoice for December attached.', date: sbAgo(60 * 50), count: 2, panel: 'invoices', attachments: 1, app: 'outlook' },
];
const SB_MAIL = {
  key: 'm1', subject: 'The contract, signed', url: 'https://mail.google.com/',
  messages: [
    { key: 'm1a', from: { name: 'Jane Park', address: 'jane@example.com' }, to: [{ name: 'You', address: 'you@example.com' }], date: sbAgo(60 * 28), snippet: 'Could you send the contract over?', body: 'Hi,\n\nCould you send the contract over? I would like to read it this weekend.\n\nJane' },
    { key: 'm1b', me: true, from: { name: 'You', address: 'you@example.com' }, to: [{ name: 'Jane Park', address: 'jane@example.com' }], date: sbAgo(60 * 27), snippet: 'Here it is.', body: 'Here it is. Tell me if anything reads oddly.' },
    { key: 'm1c', from: { name: 'Jane Park', address: 'jane@example.com' }, to: [{ name: 'You', address: 'you@example.com' }], date: sbAgo(25), snippet: 'Here it is, signed.', body: 'Here it is, signed. Can we start Monday?\n\nJane', attachments: [{ name: 'contract-signed.pdf', type: 'application/pdf' }] },
  ],
};
const SB_CAL = () => ({
  start: sbAt(0), zones: [], accounts: [{ id: 'g', name: 'Gmail' }], cards: [], stale: [], filters: [], read: new Date().toISOString(),
  items: [   /* in order, as the server gives them */
    { id: 'e1', kind: 'google', title: 'Call with Jane Park', start: sbAt(0, '10:00'), end: sbAt(0, '10:45'), colour: '#2EC4B6', workspace: 'demo', write: true },
    { id: 'e2', kind: 'google', title: 'Design review', start: sbAt(1, '14:00'), end: sbAt(1, '15:30'), colour: '#F72585', workspace: 'atelier', write: true },
    { id: 'e3', kind: 'google', title: 'Lunch with Sam', start: sbAt(3, '12:30'), end: sbAt(3, '13:30'), colour: '#2EC4B6', workspace: 'demo' },
    { id: 'e4', kind: 'swim', owner: 'agent', who: 'Main', title: 'Check the deploy', start: sbAt(2, '09:00'), end: sbAt(2, '09:30'), colour: '#2EC4B6', workspace: 'demo' },
    { id: 'e5', kind: 'swim', owner: 'you', title: 'Call the accountant', start: sbAt(4, '11:00'), end: sbAt(4, '11:30'), colour: '#F6AE2D', workspace: 'orchard' },
    { id: 'e6', kind: 'task', title: 'Launch the site', start: sbAt(4), allday: true, colour: '#2EC4B6', workspace: 'demo' },
    { id: 'e7', kind: 'google', title: 'Conference', start: sbAt(1), end: sbAt(3), allday: true, colour: '#7209B7', workspace: 'harbor' },
    { id: 'e8', kind: 'google', title: 'Stand-up', start: sbAt(2, '09:00'), end: sbAt(2, '09:15'), colour: '#F72585', workspace: 'atelier' },
  ].sort((a, b) => (a.start > b.start ? 1 : -1)),
});
const SB_KB = [
  { name: 'project.md', summary: 'How the project runs' }, { name: 'index/pricing.md' }, { name: 'index/hosting.md' },
  { name: 'research/hosting/where-to-host.md' }, { name: 'bookmarks/a2ui.md' },
];
const SB_DOCS = [{ path: 'README.md' }, { path: 'docs/VISION.md' }, { path: 'docs/CONCEPTS.md' }];
const SB_PROJECT_MD = '# Demo\n\nA made-up project, for the storybook.\n\n## How it runs\n\n- `uv run demo` starts the server on port 8000.\n- The tests: `uv run pytest`.\n\n## Where things are\n\n| Part | Where |\n|---|---|\n| API | `demo/api/` |\n| Site | `site/` |\n';
const SB_DAY = () => {
  const date = sbDay(new Date());
  return {
    date, freestyle: false, review: null, unfinished: [],
    week: { goals: [{ id: 'w1', text: 'Launch the #demo site', done: false }, { id: 'w2', text: 'Close the year\'s books', done: false }], left: [] },
    goals: [
      { id: 'g1', text: 'Pricing page', done: true, workspace: 'demo', name: 'Demo', who: [], times: 0, seen: ['thread merged'], goal: 'w1', threads: [{ workspace: 'demo', id: 't1', title: 'Pricing page for the launch', turns: 4 }] },
      { id: 'g2', text: 'Deploy the API', done: false, workspace: 'demo', name: 'Demo', who: [], times: 0, seen: [], goal: 'w1', threads: [{ workspace: 'demo', id: 't2', title: 'Deploy the API', turns: 2 }] },
      { id: 'g3', text: 'Send the invoices', done: false, workspace: 'orchard', name: 'Orchard', who: ['Ana Ruiz'], times: 1, seen: [], goal: 'w2', threads: [] },
      { id: 'g4', text: 'Answer Sam about lunch', done: false, workspace: 'zero', name: 'Zero', who: ['Sam Lee'], times: 0, seen: [], threads: [] },
    ],
    waiting: [{ id: 'g5', text: 'Waiting: Jane\'s feedback on the contract', done: false, workspace: 'demo', name: 'Demo', who: 'Jane Park', days: 3, on: date }],
    carried: [{ line: 'Write the changelog', from: 'Monday', task: 'k1', workspace: 'demo' }],
    checkins: [{ at: `${date}T10:55`, text: 'Pricing done, on to the deploy', done: ['g1'], seen: [] }],
    postponed: [{ line: 'Tidy the README', times: 2, task: 'k2', workspace: 'demo' }],
  };
};

/* What `api` answers on these screens, by path: the first that matches. */
const SB_FIX = [
  [/^\/ws\/demo\/threads(\?|$)/, () => SB_THREADS],
  [/^\/ws\/demo\/mail\?/, () => ({ mailboxes: 1, seen: sbAgo(3), panel: 'urgent_important', conversations: SB_CONVS,
    panels: { urgent_important: { count: 2, unread: 1 }, urgent: { count: 2, unread: 1 }, important: { count: 4 }, delegate: { count: 1 }, info: { count: 12, unread: 5 }, invoices: { count: 2 } } })],
  [/^\/ws\/demo\/mail\/m1$/, () => SB_MAIL],
  [/^\/ws\/demo\/calendar/, SB_CAL],
  [/^\/ws\/demo\/knowledge$/, () => SB_KB],
  [/^\/ws\/demo\/docs$/, () => SB_DOCS],
  [/^\/ws\/demo\/knowledge\/project\.md$/, () => ({ text: SB_PROJECT_MD })],
  [/^\/day\/look/, () => ({})],   /* day.js asks every 30 seconds: nothing to take over the page with */
  [/^\/day$/, SB_DAY],
];
const sbFixture = (path) => { const f = SB_FIX.find(([re]) => re.test(path)); return f ? f[1]() : undefined; };

/* ------------------------------------------------------------------ the stories */
/* Each one is a box a page function fills once it is on the page: `sbScreens` below. */
const SCREENS = [
  { id: 'chrome', title: 'Top bar and rail', source: 'web/core.js · chrome()', note: 'The bar: the logo, the workspace\'s number and name, its tabs, usage, mode and Preferences. The rail: every workspace by its number (top left its threads\' state, top right what is in focus or unread); hovered, their names.',
    route: { page: 'inbox', arg: '' }, keep: true, frame: '<div class="sb-app"><header id="bar"></header><nav id="rail" aria-label="Workspaces"></nav><div class="sb-appmain mu">The page goes here.</div></div>', draw: () => chrome() },
  { id: 'inbox', title: 'Inbox: threads', source: 'web/inbox.js · inbox(), inboxRows()', note: 'A workspace\'s home in tabs. Threads: what asks you first, then what works, today and earlier; a sub-thread under its parent, Archive on what looks finished.',
    route: { page: 'inbox', arg: 'threads' }, draw: () => inbox(true) },
  { id: 'messages', title: 'Inbox: messages', source: 'web/inbox.js · panelTabs(), panelMail() · web/mail.js · mailRow()', note: 'The mail by its panels, sorted by what it asks of you now; alerts folded apart.',
    route: { page: 'inbox', arg: 'messages' }, draw: () => inbox(true) },
  { id: 'mail', title: 'A mail conversation', source: 'web/mail.js · mail(), mailMessage()', note: 'Opened like a thread: the earlier messages folded to one line, the last one whole, and the box to reply.',
    route: { page: 'mail', arg: 'm1' }, draw: () => mail(true) },
  { id: 'calendar', title: 'Calendar', source: 'web/calpanel.js · calendar(), calDraw(), calWeek()', note: 'A week of the calendars a workspace takes, Swim\'s events and the tasks due, each in its workspace\'s colour; the agenda beside.',
    route: { page: 'calendar', arg: '' }, draw: () => calendar(true) },
  { id: 'knowledge', title: 'Knowledge', source: 'web/knowledge.js · knowledge(), mdTree()', note: 'The knowledge base and the folder\'s own files as a tree; the file open on the right, drawn as Markdown.',
    route: { page: 'knowledge', arg: 'project.md' }, draw: () => knowledge() },
  { id: 'prefs', title: 'Preferences', source: 'web/prefs.js · generalTab() · web/sliders.js · slidersHtml()', note: 'A workspace\'s Preferences, in tabs: here General, and the two sliders of Agents (Tools, H2H).',
    route: { page: 'wsadmin', arg: 'general' }, draw: () => sbPrefs() },
  { id: 'day', title: 'My day', source: 'web/day.js · dayPage(), dayGoals(), dayWaiting()', note: 'The day\'s goals under the week\'s, what waits on someone else, what is open from before, the check-ins.',
    route: { page: 'day', arg: '' }, draw: () => dayPage(true) },
  { id: 'projector', title: 'Projector', source: 'web/projector.js · projector() tabs, SHOWS', note: 'The panel beside a thread: a tab per projection (an artefact pinned first), the actions on the right, and the view of the one on screen, drawn by its kind.',
    route: { page: 'thread', arg: 'story' }, keep: true, draw: (box) => sbProjector(box) },
];
function screens() {
  return SCREENS.map((s) => story('screen-' + s.id, s.title, s.source, s.note, `<div class="sb-screen" data-sbscreen="${s.id}">${s.frame || ''}</div>`, 'sb-wide')).join('');
}

/* A page function draws into #main: the story's box takes that id while it draws, then gives it back, and the ids the
   page wrote are taken off (the next page writes the same ones), kept as data-sbid. */
async function sbPage(box, s) {
  const was = S.route, main = document.getElementById('main'), title = document.title;
  S.route = { wid: 'demo', ...s.route };
  const into = !s.keep;   /* the bar, the rail and the projector draw into ids of their own, kept: one each on the page */
  if (into) { main.id = ''; box.id = 'main'; }
  try { await s.draw(box); }
  catch (err) { console.error(s.title, err); box.insertAdjacentHTML('beforeend', `<p class="sb-err">Could not draw: ${esc(err.message)}</p>`); }
  finally {
    if (into) { box.id = ''; main.id = 'main'; }
    if (into) box.querySelectorAll('[id]').forEach((el) => { el.dataset.sbid = el.id; el.removeAttribute('id'); });
    S.route = was; document.title = title;
    applyTheme(SB.colour);   /* chrome() puts the workspace's colour on the page */
  }
}
async function sbScreens() {
  for (const s of SCREENS) {
    const box = document.querySelector(`[data-sbscreen="${s.id}"]`);
    if (box) await sbPage(box, s);
  }
}

/* Preferences: the page's frame as wsAdmin() writes it, its General tab and the Agents tab's sliders. wsAdmin itself
   draws every tab's helpers, from files the storybook does not load. */
function sbPrefs() {
  const w = ws(), c = {
    has: (list, v) => (w[list] || []).includes(v),
    part: (v, a, b) => `<label class="line check"><input class="fix" type="checkbox" checked><span class="on">${a}</span><span class="mu" style="flex-grow:3">${b}</span></label>`,
    toggle: (list, v, a, b) => `<label class="line check"><input class="fix" type="checkbox" ${(w[list] || []).includes(v) ? 'checked' : ''}><span class="on">${a}</span><span class="mu" style="flex-grow:3">${b}</span></label>`,
  };
  const tabs = PREF_TABS.filter(([id]) => !['screens'].includes(id));
  $('#main').innerHTML = `<div class="page gap">
    <header class="stack" style="gap:12px"><h1>Preferences</h1>
      <div class="mu">For ${esc(w.name)} only. It takes from <a href="#/w/zero/admin/general">Settings</a>, which are Zero's, what it ticks here.</div>
      <nav class="ptabs" role="tablist">${tabs.map(([id, label]) => `<button role="tab" aria-selected="${id === 'general'}" class="${id === 'general' ? 'on' : ''}">${label}</button>`).join('')}</nav></header>
    ${generalTab(w, false, c)}
    <section class="stack"><h2>How far the agent goes by itself</h2>${slidersHtml(w, false)}</section></div>`;
}

/* The projector: its frame is index.html's own (read with the stylesheets), its tabs written as projector() writes
   them, and the view of the tab on screen drawn by its entry of SHOWS. projector() itself reads the dock's state. */
const SB_PROJ = [
  { id: 'p1', title: 'Pricing', name: 'pricing.csv', artefact: true, text: 'Plan,Price,Threads a month\nFree,0,10\nSolo,12,Unlimited\nTeam,30,Unlimited\n' },
  { id: 'p2', title: 'Home page mockup', name: 'home.html' },
  { id: 'p3', title: 'Architecture', name: 'architecture.svg' },
];
async function sbProjector(box) {
  const frame = SB.frames.projector || '<aside id="projector"><div id="projbar"><div id="projtabs"></div><div id="projacts"></div></div><div id="projview"></div></aside>';
  box.innerHTML = frame;
  const aside = box.querySelector('#projector');
  aside.hidden = false; aside.classList.add('sb-proj');
  const on = SB_PROJ[0];
  const x = (p) => `<span class="x" role="button" aria-label="Close ${esc(p.title)}" title="Close tab">×</span>`;
  box.querySelector('#projtabs').innerHTML = SB_PROJ.map((p) => `<button role="tab" class="${p === on ? 'on' : p.id === 'p3' ? 'fresh' : ''}" aria-selected="${p === on}" title="${esc(p.title)}">${PIC[kindOf(p)]}<span class="nm">${esc(p.title)}</span><span class="x mk" role="button" aria-label="Bookmark" title="Bookmark">${PIC.bookmark}</span>${p.artefact ? `<span class="x pin" role="button" title="An artefact of this thread. Click to unpin it">${PIC.pin}</span>` : x(p)}</button>`).join('')
    + `<button aria-label="New browser tab" title="New tab (Cmd+T)">${pic('<path d="M12 5v14M5 12h14"/>')}</button>`;
  box.querySelector('#projacts').innerHTML = `<button class="on" aria-pressed="true" title="An artefact of this thread. Click to unpin it">${PIC.pin}</button><a href="#" title="Open it on its own">Open</a><button title="Close">Close</button>`;
  const view = box.querySelector('#projview');
  view.hidden = false;
  const src = 'data:text/csv;charset=utf-8,' + encodeURIComponent(on.text);
  await SHOWS.find((k) => k.name === kindOf(on)).draw(view, on, src);
}
