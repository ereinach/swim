/* The storybook (storybook.html): every design choice of Swim on one page, each piece drawn by the app's own code.
   Each story is a <section data-story> that names the file drawing it, so a note made with Annotate says where to change it.
   Nothing here talks to the server but two reads: index.html (its stylesheets) and /api/state (the workspaces' colours,
   when Swim answers). The buttons of the cards do nothing: `api` is replaced by one that says so. */
'use strict';

/* What the renderers read from the app's state, as a thread page would hold it. */
S.route = { wid: 'demo', page: 'thread', arg: 'story' };
S.models = { sources: [] };
S.workspaces = SB_WORKSPACES;   /* pages.js */
S.settings = { preferences: { permission_mode: 'auto', quick_keys: 'Alt+Space' } };
S.tools = { global: {}, levels: {} };
S.usage = { runtime: 'Claude Code', status: 'allowed', windows: { five_hour: { used: 0.42 }, seven_day: { used: 0.31 } } };
S.bank = ['#C2F970', '#F72585', '#FBFF12', '#2EC4B6', '#6FFFE9', '#F6AE2D', '#B9FAF8', '#7209B7', '#4F772D', '#F95738'];   /* store.BANK */
if (typeof modelName !== 'function') window.modelName = (id) => id;
if (typeof attached !== 'function') window.attached = () => '';
if (typeof ws !== 'function') window.ws = () => S.workspaces[0];
if (typeof ctxOf !== 'function') window.ctxOf = (c) => c && c.window && c.used   /* dock.js's, which the storybook does not load */
  ? { pct: Math.round(100 * c.used / c.window), frac: c.used / c.window, text: `${Math.round(100 * c.used / c.window)}% of the context used`, warn: c.used / c.window >= 0.6 || c.used >= 200000 } : null;
/* dock.js's badges and h2h.js's tag, as they are written there: both files run the app (the dock, a poll of the server). */
if (typeof countBadge !== 'function') window.countBadge = (n) => (n ? `<span class="msgb" title="${n} messages">${ICON.msgs}<span class="cond">${n}</span></span>` : '');
if (typeof projBadge !== 'function') window.projBadge = (n) => (n ? `<span class="msgb" title="${n} projections">${ICON.proj}<span class="cond">${n}</span></span>` : '');
if (typeof ctxBadge !== 'function') window.ctxBadge = (context) => { const c = ctxOf(context); return c ? `<span class="ctxb ${c.warn ? 'warn' : ''}" title="${esc(c.text)}">${c.warn ? ICON.warn : ring(c.frac, 12)}<span class="cond">${c.pct}%</span></span>` : ''; };
if (typeof readyTag !== 'function') window.readyTag = (on) => (on ? '<span class="readytag" title="A reply is ready for you to read and send">Reply ready</span>' : '');
if (typeof go !== 'function') window.go = (hash) => sbToast(`Opens ${hash}: links do nothing in the storybook.`);

/* A button of a card would call the server: here it says what it would have done, and nothing changes. */
api = async (path, method = 'GET') => {   /* a read answers empty (a card that asks what is connected gets nothing) */
  if (method !== 'GET') { sbToast(`${method} ${path}: buttons do nothing in the storybook.`); return {}; }
  const made = sbFixture(path);   /* a screen's page function asking for its data (pages.js) */
  if (made !== undefined) return made;
  const asks = /\/connect\?ids=([^&]*)/.exec(path);   /* a service asked for: not connected yet, as the card first shows it */
  return { items: asks ? decodeURIComponent(asks[1]).split(',').map((a) => ({ kind: 'cli', id: a, ask: a, name: a, connected: false })) : [] };
};
function sbToast(text) {
  const t = document.getElementById('sbtoast') || Object.assign(document.createElement('div'), { id: 'sbtoast' });
  t.textContent = text; document.body.appendChild(t); t.classList.add('on');
  clearTimeout(t.timer); t.timer = setTimeout(() => t.classList.remove('on'), 2400);
}

/* The stylesheets index.html links, in its order: the storybook styles what the app styles. */
async function sbStyles() {
  const html = await (await fetch('index.html')).text();
  const doc = new DOMParser().parseFromString(html, 'text/html');
  const links = [...doc.querySelectorAll('link[rel=stylesheet]')].map((l) => l.getAttribute('href')).filter((h) => h.startsWith('/') && !h.includes('vendor')).map((h) => h.slice(1));   /* relative: the page may be served under a prefix (/dev/<port>/) */
  SB.frames.projector = doc.querySelector('#projector')?.outerHTML || '';   /* the projector's own frame (pages.js) */
  const mine = document.querySelector('link[href="storybook/storybook.css"]');
  await Promise.all(links.map((href) => new Promise((ok) => {
    const l = Object.assign(document.createElement('link'), { rel: 'stylesheet', href, onload: ok, onerror: ok });
    document.head.insertBefore(l, mine);   /* the storybook's own last, so it can lay out the page around them */
  })));
  return links;
}

/* ------------------------------------------------------------------ the page */
const SB = { colour: localStorage.getItem('sb:colour') || '#2EC4B6', css: [], samples: [], frames: {} };
const sbTime = new Date().toISOString();
/* One story: a title, the file that draws it, a line on what it is for, and the piece itself. */
const story = (id, title, source, note, body, cls = '') => `<section class="sb-story ${cls}" id="${id}" data-story="${esc(title)}" data-source="${esc(source)}">
  <header class="sb-head"><h3>${esc(title)}</h3><code class="sb-src">${esc(source)}</code></header>
  ${note ? `<p class="sb-note">${esc(note)}</p>` : ''}<div class="sb-body">${body}</div></section>`;
/* A thread of one message, its last: a card on it is live, as on the reply the owner reads now. */
const sbThread = (m, extra = {}) => ({ id: 'story', who: 'Main', messages: [m], tasks: [], running: false, approvals: [], ...extra });
let sbId = 0;
const sbAgent = (text, more = {}) => ({ role: 'agent', who: 'Main', time: sbTime, text, ...more, id: ++sbId });
/* Every story's messages, as one thread: what a card looks up after it is drawn (an A2UI surface, by its key) finds
   its message there, while each story draws from a thread of its own, where its message is the last. */
const SB_ALL = { id: 'story', who: 'Main', messages: [], tasks: [], running: false, approvals: [] };
function sbMessage(m, extra) {
  const t = sbThread(m, extra);
  SB_ALL.messages.push(m);
  return `<div class="msgs sb-msgs">${message(t, m, 0, 'last')}</div>`;
}

const LAYERS = [['--z-page', 'the dock, the alerts'], ['--z-pop', 'menus, tooltips, hover cards'], ['--z-cover', 'the projector over the page'], ['--z-float', 'the find bar, the voice pill']];

function foundations() {
  const vars = themeOf(SB.colour);
  const sw = PALETTE.map(([k, label]) => `<div class="sb-swatch" data-token="--${k}"><span style="background:var(--${k})"></span><b>${esc(label)}</b><code>--${k}</code><small class="mu">${esc(vars['--' + k] || '')}</small></div>`).join('');
  const bank = S.bank.map((c) => `<button type="button" class="sw" data-sbcolour="${c}" style="background:${c}" title="${c}" aria-label="Colour ${c}"></button>`).join('');
  const one = (c) => { const v = themeOf(c); return `<div class="sb-mini" style="${Object.entries(v).map(([k, x]) => `${k}:${x}`).join(';')}"><span class="num" style="color:var(--ac)">${esc(c || 'Zero')}</span><span class="sb-dots">${['fill', 'ac', 'fg', 'mu', 'line', 'tint', 'adv'].map((k) => `<i style="background:var(--${k})"></i>`).join('')}</span></div>`; };
  return [
    story('palette', 'Palette', 'web/core.js · themeOf()', 'One colour per workspace; every other colour is worked out from it, for dark and for light. Pick one to redraw the whole page in it.',
      `<div class="sb-swatches">${sw}</div><div class="swatches">${bank}<label class="sw custom" title="Any colour"><input type="color" id="sbany" value="${esc(SB.colour)}" aria-label="Any colour"></label></div>`),
    story('palettes', 'Every workspace colour', 'web/core.js · themeOf()', 'The bank of colours a workspace picks from, each with the palette it makes.',
      `<div class="sb-minis">${[null, ...S.bank].map(one).join('')}</div>`),
    story('type', 'Type', 'web/base.css · body, h1, h2, .cond, .num', 'IBM Plex Sans, light by default; Plex Sans Condensed for small labels; Kode Mono for numbers; Plex Mono for code.',
      `<h1>Heading one, 32 px, 500</h1><h2 style="margin-top:12px">Heading two, 14 px, 500</h2>
       <p>Body text, 14 px, weight 300, line height 1.5. <span class="on">.on: the text that matters, 500.</span> <span class="mu">.mu: what can be read past.</span></p>
       <p class="msg"><span class="body">A reply's text, 13.5 px, line height 1.65, in the soft colour.</span></p>
       <p><span class="cond">.cond: IBM Plex Sans Condensed, 13 px, for labels and states</span></p>
       <p><span class="num">.num 01 02 0a 3b · 12:40</span> &nbsp; <code>code: IBM Plex Mono</code></p>
       <p class="note">.note: 13 px, muted, at most 620 px wide, under a setting or a card.</p>`),
    story('layers', 'Layers', 'web/base.css · :root --z-*', 'What overlaps names a layer, never a number. Overlays (modals, take-overs) are dialogs in the browser\'s top layer, above them all.',
      `<div class="sb-layers">${LAYERS.map(([k, what], n) => `<div style="margin-left:${n * 28}px"><code>${k}</code> <span class="mu">${esc(what)}</span></div>`).join('')}</div>`),
    story('life', 'Life icons', 'web/life.js · Life.icon(), Life.face()', 'States drawn as Conway\'s Game of Life: each one a pattern that lives a few generations. An agent\'s face is a soup seeded from its name.',
      `<div class="sb-row">${['working', 'thinking', 'waiting', 'asking', 'idle', 'done', 'sending', 'failed', 'needs'].map((k) => `<figure>${Life.icon(k, { size: 28 })}<figcaption class="cond">${k}</figcaption></figure>`).join('')}</div>
       <div class="sb-row">${['Main', 'Zero', 'SDR', 'Accountant', 'Noctambulist'].map((n) => `<figure>${Life.face(n, { size: 32, live: n === 'Main' })}<figcaption class="cond">${n}</figcaption></figure>`).join('')}</div>`),
  ].join('');
}

function controls() {
  return [
    story('buttons', 'Buttons', 'web/base.css · button, .pill, .outline, .icon, button.adv', 'A plain button is muted text; a pill is the main action, filled with the workspace\'s colour; an outline is a second action; red is for what destroys.',
      `<div class="inline"><button type="button">Plain button</button><button type="button" class="pill">Pill</button><button type="button" class="pill yes">Pill, yes</button><button type="button" class="outline">Outline</button>
       <button type="button" class="adv">Undoable (adv)</button><button type="button" class="adv hard">Destructive (adv hard)</button>
       <button type="button" class="icon" title="Icon button" aria-label="Icon button"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg></button></div>`),
    story('fields', 'Fields', 'web/base.css · .field, select.field, textarea.field', 'Fields have no border: a tinted fill, rounded.',
      `<div class="stack" style="max-width:520px"><input class="field" placeholder="A field, its placeholder muted"><select class="field"><option>A select</option><option>Another</option></select>
       <label class="check"><input type="checkbox" checked> A checkbox with its label</label></div>`),
    story('composer', 'Message box', 'web/base.css · .composer', 'Where the owner writes to the agent: a tinted box that grows with the text.',
      `<div class="composer" style="max-width:640px"><textarea rows="1" placeholder="Message Main"></textarea><button type="button" class="pill">Send</button></div>`),
    story('lines', 'Lines and notes', 'web/base.css · .line, .note, .meter', 'Settings and lists are lines with a hairline between them.',
      `<div style="max-width:640px"><div class="line"><span class="on">Name</span><span class="grow">Demo</span><button class="fix">Change</button></div>
       <div class="line"><span class="on">Folder</span><span class="mu grow">~/code/demo</span></div></div><p class="note">A note under a setting says what it does.</p>
       <div style="max-width:300px;margin-top:16px"><div class="meter"><div style="width:40%"></div></div></div>`),
    story('plan', 'Plan', 'web/thread.js · threadParts() .plan', 'The thread\'s plan beside the conversation: each step\'s state as a Life icon.',
      `<div class="plan" style="max-width:300px"><div class="top"><div class="on">Plan</div><div class="mu" style="font-size:13px">2 of 5</div></div><div class="meter"><div style="width:40%"></div></div>
       <div style="padding-top:6px">${[['done', 'The parser'], ['done', 'The cards'], ['run', 'The tests'], ['block', 'The owner\'s go-ahead'], ['todo', 'Merge']].map(([s, x]) => `<div class="task ${s}">${{ run: Life.icon('working', { size: 10 }), block: Life.icon('waiting', { size: 10 }), done: Life.icon('done', { size: 10 }) }[s] || '<i></i>'}<span>${esc(x)}</span><small>${s === 'run' ? 'Main' : s === 'block' ? 'Needs you' : ''}</small></div>`).join('')}</div></div>`),
  ].join('');
}

function conversation() {
  const you = { id: ++sbId, role: 'user', who: 'you', time: sbTime, text: 'Could we create a storybook of all the components?' };
  const t2 = { id: 'story', who: 'Main', messages: [you, sbAgent('Yes: here it is, drawn by the app\'s own code.')], tasks: [], running: false, approvals: [] };
  const two = `<div class="msgs sb-msgs">${daySep(sbTime)}${message(t2, you, 0, '')}${message(t2, t2.messages[1], 1, 'last')}</div>`;
  const run = { ...sbThread(you), running: true, activity: 'Reading swim/web/blocks.js', messages: [you], draft: '' };
  const lines = threadParts(run).msgs;
  const closing = threadParts(sbThread(sbAgent('Done.'), { suggest_archive: 'The storybook shows every component.' })).msgs;
  const onwardMsg = { id: ++sbId, role: 'user', who: 'Swim', time: sbTime, text: 'Carry on', onward: { n: 2, of: 10 } };
  const onward = `<div class="msgs sb-msgs">${message(sbThread(onwardMsg), onwardMsg, 0, 'last')}</div>`;
  return [
    story('messages', 'Messages', 'web/thread.js · message()', 'The owner\'s message on the right in a tint, the agent\'s on the left with its face and a rail in its colour.', two),
    story('working', 'At work', 'web/thread.js · threadParts() .working', 'While the agent works: what it does now, and Stop.', `<div class="msgs sb-msgs">${lines}</div>`),
    story('onward', 'Carried on by itself', 'web/thread.js · message() m.onward', 'A turn Swim started because the plan had steps left: one muted line.', onward),
    story('closing', 'Suggests archiving', 'web/thread.js · threadParts() .closing', 'The agent says the goal is met; the owner archives.', `<div class="msgs sb-msgs">${closing}</div>`),
  ].join('');
}

function trouble() {
  const last = sbAgent('I stopped here.');
  const card = (fn, extra) => `<div class="msgs sb-msgs">${fn(sbThread(last, extra))}</div>`;
  return [
    story('failed', 'The turn stopped', 'web/blocks.js · failedCard', 'An error that ended the turn, with Retry.', card(failedCard, { failed: { tries: 2 } })),
    story('stalled', 'Stalled', 'web/blocks.js · stalledCard', 'Carrying on by itself stopped short of the plan.', card(stalledCard, { onward: { stalled: 'Main ticked no step in its last turn.' } })),
    story('limit', 'Session limit', 'web/blocks.js · limitCard', 'The subscription\'s window is used up; it carries on when it resets.', card(limitCard, { limit: { resets: Date.now() / 1000 + 5400, resume: true } })),
    story('context', 'Context almost full', 'web/blocks.js · contextCard', 'Compact, or carry on in a fresh thread.', card(contextCard, { context: { used: 170000, window: 200000 } })),
  ].join('');
}

const GROUPS = [['foundations', 'Foundations'], ['controls', 'Controls'], ['screens', 'Screens'], ['conversation', 'Conversation'], ['cards', 'Cards'], ['figures', 'Drawings'], ['trouble', 'When something stops']];
function samples(group) {
  return SB.samples.filter((s) => s.group === group).map((s) => {
    let body;
    try { body = sbMessage(sbAgent(s.message.text, s.message)); } catch (err) { body = `<p class="sb-err">Could not draw: ${esc(err.message)}</p>`; console.error(s.title, err); }
    return story(s.id, s.title, s.source, s.note, body);
  }).join('');
}
function section(key) {
  const safe = (fn) => { try { return fn(); } catch (err) { console.error(key, err); return `<p class="sb-err">Could not draw: ${esc(err.message)}</p>`; } };
  const body = { foundations, controls, screens, trouble }[key] ? safe({ foundations, controls, screens, trouble }[key])
    : key === 'conversation' ? safe(conversation) + samples('conversation') : samples(key);
  return `<div class="sb-group" id="g-${key}"><h2 class="sb-gtitle">${esc(GROUPS.find((g) => g[0] === key)[1])}</h2>${body}</div>`;
}

function draw() {
  applyTheme(SB.colour);
  document.documentElement.style.colorScheme = S.dark ? 'dark' : 'light';
  $('#sbbar').innerHTML = `<div class="sb-title">${Life.logo({ cell: 2 })}<b>Storybook</b><span class="mu">Swim's design, drawn by its own code</span></div>
    <div class="sb-tools"><button type="button" class="outline" id="sbmode">${S.dark ? 'Light' : 'Dark'}</button><span class="mu cond">${SB.css.length} stylesheets · ${SB.samples.length} sample replies</span></div>`;
  SB_ALL.messages = []; sbId = 0;
  for (const k in SURF) delete SURF[k];   /* the surfaces are drawn again, in the new colours */
  const html = GROUPS.map(([k]) => section(k)).join('');
  S.thread = SB_ALL;
  $('#sbmain').innerHTML = html;
  sbScreens().catch((err) => console.error('screens', err));   /* each screen drawn by its page function, once on the page (pages.js) */
  $('#sbnav').innerHTML = GROUPS.map(([k, label]) => `<div class="sb-navg"><a href="#g-${k}" class="on">${esc(label)}</a>${[...document.querySelectorAll(`#g-${k} .sb-story`)].map((s) => `<a href="#${s.id}">${esc(s.dataset.story)}</a>`).join('')}</div>`).join('');
  document.dispatchEvent(new Event('sb:drawn'));
}

/* A screen's links and tabs would leave the page: they say where they go instead. */
document.addEventListener('click', (e) => {
  const to = e.target.closest('#sbmain [data-go], #sbmain a[href^="#/"], #sbmain #mode');
  if (!to) return;
  e.preventDefault(); e.stopImmediatePropagation();
  if (to.id === 'mode') { S.dark = !S.dark; draw(); return; }
  sbToast(`Opens ${to.dataset.go || to.getAttribute('href')}: links do nothing in the storybook.`);
}, true);
document.addEventListener('click', (e) => {
  const c = e.target.closest('[data-sbcolour]');
  if (c) { SB.colour = c.dataset.sbcolour; localStorage.setItem('sb:colour', SB.colour); draw(); return; }
  if (e.target.closest('#sbmode')) { S.dark = !S.dark; draw(); }
});
document.addEventListener('change', (e) => {
  if (e.target.id === 'sbany') { SB.colour = e.target.value; localStorage.setItem('sb:colour', SB.colour); draw(); }
});

(async () => {
  SB.css = await sbStyles().catch(() => []);
  SB.samples = (await (await fetch('storybook/samples.json')).json().catch(() => ({}))).stories || [];
  try {   /* the colours Swim offers, when it is the one serving this page */
    const st = await (await fetch('api/state', { headers: { 'X-Swim': '1' } })).json();
    if ((st.colours || []).length) S.bank = st.colours;
  } catch { /* served by something else: the bank above */ }
  draw();
})();
