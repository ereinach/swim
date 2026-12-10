'use strict';

/* ------------------------------------------------------------- agents */
function agents() {
  const w = ws(), arg = S.route.arg;
  if (arg === 'new') return agentNew();   /* the specialists and their pages are in agents.js */
  if (arg === 'import') return agentImport();
  if (arg) return agentPage(arg);
  /* What the main agent runs with here: the workspace's own choice, or Zero's (Settings), which are Zero's own. */
  const p = S.settings.preferences, mine = w.id !== 'zero' && (w.model || w.model_source);
  const perm = (w.id !== 'zero' && w.permission_mode) || p.permission_mode;
  const [model, source] = mine ? [w.model, w.model_source] : [p.model, p.model_source];
  const runner = runnerName((w.id !== 'zero' && w.runner) || p.runner);
  $('#main').innerHTML = `<div class="page stack"><div class="head" style="padding-bottom:8px"><h1>Agents</h1>
      <div class="inline"><button data-go="${base()}/agents/import">Import</button><button class="pill" data-go="${base()}/agents/new" data-layer="ctrl" data-key="n">New agent</button></div></div>
    <div><div class="line mu" style="border:0;font-size:13px"><span>Agent</span><span>Runs on</span><span>Permissions</span><span>Model</span></div>
    <div class="line"><span class="on agent">${Life.face(agentName(w), { size: 32, live: !!w.working })}${esc(agentName(w))}</span><span>${esc(runner)}</span>
      <span>${esc(modeText(perm))}</span><span>${esc(modelLabel(model, source, w.models || S.models))}</span></div></div>
    <div class="note">${esc(agentName(w))} runs as ${esc(runner)} on this computer, in the workspace folder, on your own subscription. What it runs on, its permissions, model and tool preferences are set in <a href="${base()}/admin/agents">${w.id === 'zero' ? 'Settings' : 'Preferences'}, Agents</a>.</div>
    <h2 style="padding-top:24px">Specialists</h2><div id="specialists"></div>
    <h2 style="padding-top:24px">Skills catalogue</h2><div id="library"></div></div>`;
  return agentsPart();
}

/* ----------------------------------------------------------------- admin
   Helpers of Preferences (prefs.js). Two levels: Settings, which is Zero's Preferences, sets preferences,
   connections and keys once. Another workspace's Preferences fine-tune them: its own preferences, and which
   connections and keys its agents get. Nothing is on in a workspace until switched on there. */
/* What agents run on (runners/ on the server): Claude Code or Codex, each said installed or not. */
const runnerName = (id) => (S.runners.find((r) => r.id === (id || 'claude')) || { name: id || 'Claude Code' }).name;
const runnerOption = (r, value) => `<option value="${esc(r.id)}" ${r.id === value ? 'selected' : ''}>${esc(r.name)}${r.installed ? '' : ' (not installed)'}</option>`;
const runnerSelect = (id, value, inherit) => `<select class="field" id="${id}" aria-label="Runs on">${inherit ? `<option value="">From Zero: ${esc(runnerName(inherit))}</option>` : ''}${S.runners.map((r) => runnerOption(r, value)).join('')}</select>`;
const RUNNER_NOTE = '<div class="note">What the agents run on, with your own subscription: Claude Code (<code>claude</code>) or Codex (<code>codex</code>), installed and signed in on this computer. On Codex, a thread runs in Codex\'s own sandbox: Swim\'s tool preferences and approvals do not apply there, and writing a reply again, compacting in place, copying a conversation into a sub-thread and fast mode are Claude Code\'s only. Claude\'s models are for Claude Code; Codex runs on the model it is set to.</div>';
/* Permission modes, named after the alignment chart: lawful asks more, chaotic less; good stays careful. */
const MODE = {
  plan: ['Lawful good', 'plan only, change nothing'],
  default: ['Lawful neutral', 'ask for everything'],
  acceptEdits: ['Neutral good', 'edit files, ask for the rest'],
  auto: ['Chaotic good', 'free rein, asks before anything it cannot undo'],
  bypassPermissions: ['Chaotic neutral', 'full autonomy, asks only before deleting production data'],
  evil: ['Chaotic evil', 'full autonomy, never asks anything'],
};
const modeText = (m) => MODE[m] ? `${MODE[m][0]} · ${MODE[m][1]}` : m || '';
const MODE_NOTE = '<div class="note">Lawful asks more, chaotic asks less. Chaotic good lets Claude Code\'s own judge pass routine work and stop what looks out of line, and Swim always asks you before anything that cannot be taken back: deleting, pushing, publishing or deploying, sending data out, writing outside the thread\'s folder, or a connection that sends, pays or deletes. It also asks before Main changes Swim itself beyond what it is taught to do, such as merging a thread, answering an approval or changing these preferences. Chaotic neutral asks only before deleting production data: rows or tables of a database, infrastructure, a remote\'s history or a repository, data on another server or through a connection, or something in Swim. Deleting files on this computer is not asked. Chaotic evil never asks anything, not even before deleting production data, organizing your accounts or changing these preferences. Main still works on its own branch, so the folder changes only when you merge.</div>';
const keyRow = (k, rm) => `<div class="line"><span class="on"><code>${esc(k.name)}</code></span><span class="mu" style="flex-grow:2">${k.hint ? 'ends in ' + esc(k.hint) : 'saved'}</span><button class="fix adv hard" ${rm}="${esc(k.name)}">Remove</button></div>`;
const keyForm = (id) => `<form class="inline" id="${id}"><input class="field" name="name" placeholder="Name, for example STRIPE_API_KEY" aria-label="Key name" spellcheck="false" autocomplete="off" required><input class="field" name="value" type="password" placeholder="Value" aria-label="Key value" autocomplete="off" style="flex-grow:2" required><button class="pill">Save key</button></form>`;
const none = (text) => `<div class="line mu" style="font-size:13px"><span>${text}</span></div>`;

/* The model menu: what the main agent can run on within reach of this scope (the Claude sign-in of this
   computer, an Anthropic API key), each with its models. The source decides who pays. An option's
   value is "source|model". A saved choice that is no longer within reach stays listed, marked. */
const DEFAULT_MODEL = "Claude Code's default";
const modelName = (id) => (S.models.sources.flatMap((x) => x.models).find((m) => m.id === id) || {}).name || id;
function modelLabel(model, source, m) {
  const src = m.sources.find((x) => x.id === source);
  const where = src ? src.name : source === 'ANTHROPIC_API_KEY' ? 'Anthropic API key, not switched on here: runs on the sign-in' : '';
  return (model ? modelName(model) : DEFAULT_MODEL) + (where ? ' · ' + where : '');
}
function modelSelect(id, model, source, m, inherit) {
  const v = model || source ? `${source || ''}|${model || ''}` : '';
  let found = !v;
  const groups = m.sources.map((src) => `<optgroup label="${esc(src.name)}">${[{ id: '', name: DEFAULT_MODEL }, ...src.models].map((x) => {
    const val = `${src.id}|${x.id}`; found = found || val === v;
    const tag = m.sources.length > 1 ? (src.id === 'login' ? ' · sign-in' : ' · API key') : '';  /* tells them apart once closed */
    return `<option value="${esc(val)}" ${val === v ? 'selected' : ''}>${esc(x.name + tag)}</option>`;
  }).join('')}</optgroup>`).join('');
  const lost = found ? '' : `<option value="${esc(v)}" selected>${esc(model ? modelName(model) : DEFAULT_MODEL)}${source ? ' (not within reach here)' : ''}</option>`;
  return `<select class="field" id="${id}" aria-label="Model"><option value="">${esc(inherit)}</option>${lost}${groups}</select>`;
}
const modelValue = (el) => { const [model_source, model] = el.value ? el.value.split('|') : ['', '']; return { model_source, model }; };
function modelNote(m) {
  if (!m.other.length) return '';
  const list = m.other.map((o) => `<code>${esc(o.key)}</code> (${esc(o.provider)})`).join(', ');
  return `<div class="note">Also within reach: ${list}. the main agent runs on Claude Code, which runs Claude models only, so ${m.other.length === 1 ? 'this key is' : 'these keys are'} for agents and tools that call ${m.other.length === 1 ? 'that provider' : 'those providers'} themselves.</div>`;
}

/* Apps: the owner's accounts on outside services (a mailbox, a Slack), through Composio.
   Connected once in Settings, then ticked workspace by workspace in Preferences. */
const APPS_KEY = 'COMPOSIO_API_KEY';
const appState = (a) => a.status === 'ACTIVE' ? '' : esc(a.status.toLowerCase().replace(/_/g, ' '));
/* A sign-in that was started and never finished. */
const unfinished = (a) => /authorization/i.test(a.why || '');
/* A connection is at an address, or a command this computer runs (settings.py). */
const connWhere = (c) => c.command ? `<code>${esc([c.command, ...c.args].join(' '))}</code>${c.missing && c.missing.length ? ' · not found on this computer' : ''}` : esc(c.url);
const connKeys = (c) => c.command ? (c.keys.length ? `gets <code>${c.keys.map(esc).join('</code>, <code>')}</code>` : '') : (c.key ? `sends <code>${esc(c.key)}</code>` : '');
/* The last check of each connection, by id (mcpcheck.py): true while it runs, then its answer. Kept until the page reloads. */
const CHECKS = {};
function connCheck(c) {
  const r = CHECKS[c.id];
  if (!r || r === true) return '';
  if (!r.ok) return `<div class="note">Does not work: ${esc(r.error)}</div>`;
  const names = r.tools.slice(0, 12).map((t) => `<code>${esc(t)}</code>`).join(', ');
  return `<div class="note">Works: ${r.tools.length} tool${r.tools.length === 1 ? '' : 's'}${r.tools.length ? ': ' + names + (r.tools.length > 12 ? ', …' : '') : ''}.</div>`;
}
/* Names of the apps Composio knows by a slug (the autocomplete field takes any other). */
const PICKS = [['gmail', 'Gmail'], ['googlecalendar', 'Google Calendar'], ['googledrive', 'Google Drive'], ['googlesheets', 'Google Sheets'],
  ['googledocs', 'Google Docs'], ['google_search_console', 'Search Console'], ['google_analytics', 'Google Analytics'], ['googleads', 'Google Ads'],
  ['metaads', 'Meta Ads'], ['slack', 'Slack'], ['notion', 'Notion'], ['github', 'GitHub'], ['linear', 'Linear'], ['hubspot', 'HubSpot']];
/* Composio's own logo for an app; offline, its first letter. */
const appIcon = (slug, name) => `<span class="appicon" data-letter="${esc(name[0])}"><img src="https://logos.composio.dev/api/${encodeURIComponent(slug)}" alt="" loading="lazy" onerror="this.remove()"></span>`;
/* Apps reached through the desktop app rather than Composio (sessions.py): [slug, name, sign-in page]. One with no
   sign-in page is read from the Mac's own app (WhatsApp). */
const WEB_PICKS = [['linkedin', 'LinkedIn', 'https://www.linkedin.com/login'], ['whatsapp', 'WhatsApp', '']];
const appName = (slug) => ([...PICKS, ...WEB_PICKS].find(([s]) => s === slug) || [, slug])[1];
/* What a web app's row says: who is signed in, when it was last read, or why it stopped. */
const webState = (x) => x.status === 'OFF' ? 'off' : x.status === 'SIGNED_OUT' ? (x.app === 'whatsapp' ? 'WhatsApp Desktop not found: open it on the Mac' : 'signed out: sign in again')
  : x.error ? `<span style="color:var(--adv)">${esc(x.error)}</span>` : x.seen ? `read ${when(x.seen, true)}` : 'not read yet';
/* The app's name completes from every service Composio supports, with its logo: the slug is what the field holds. */
let APPS = null;
function appFind(el, box) {
  let hits = [], pick = 0;
  const close = () => { hits = []; box.hidden = true; };
  const take = () => { const a = hits[pick]; if (a) el.value = a.slug; close(); };
  const draw = () => {
    if (!hits.length) return close();
    box.innerHTML = hits.map((a, i) => `<button type="button" role="option" data-i="${i}" aria-selected="${i === pick}" class="${i === pick ? 'on' : ''}">
      ${a.logo ? `<img src="${esc(a.logo)}" alt="" loading="lazy">` : '<span class="nologo"></span>'}<b>${esc(a.name)}</b><small>${esc(a.slug)}</small></button>`).join('');
    box.hidden = false;
    box.querySelectorAll('button').forEach((b) => { b.onmousedown = (e) => { e.preventDefault(); pick = +b.dataset.i; take(); }; });
  };
  const update = async () => {
    const q = el.value.trim().toLowerCase();
    if (!q) return close();
    if (!APPS) APPS = await api('/accounts/apps').catch(() => []);
    const rank = (a) => { const n = a.name.toLowerCase(); return n.startsWith(q) || a.slug.startsWith(q) ? 0 : n.includes(q) || a.slug.includes(q) ? 1 : 2; };
    hits = APPS.map((a) => [rank(a), a]).filter(([r]) => r < 2).sort((x, y) => x[0] - y[0]).slice(0, 8).map(([, a]) => a);
    pick = 0; draw();
  };
  el.addEventListener('input', update);
  el.addEventListener('blur', close);
  el.addEventListener('keydown', (e) => {
    if (!hits.length || e.isComposing) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { pick = (pick + (e.key === 'ArrowDown' ? 1 : hits.length - 1)) % hits.length; draw(); }
    else if (e.key === 'Tab' || e.key === 'Enter') take();
    else if (e.key === 'Escape') close();
    else return;
    e.preventDefault();
  });
}
