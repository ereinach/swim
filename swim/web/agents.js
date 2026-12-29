/* Agents: the specialists the owner hires, beside the main agent. An agent is a folder that grows: its brief,
   its own skills, a cheatsheet it writes for itself and notes on the feedback it was given. A
   general agent works in every workspace; a workspace agent only in its own. The page of an agent
   shows what it holds and every change it made to itself, each of which can be undone.
   Loaded before core.js, whose helpers ($, esc, api, go, base, guard, md, when, ws) it uses when a
   page is drawn. */
'use strict';

const AG = { list: null, wid: '' };
const SCOPE = { global: 'Every workspace', workspace: 'This workspace only' };
const apath = () => `/ws/${S.route.wid}/agents`;
const scopeSelect = (id, scope) => (S.route.wid === 'zero' ? '' : `<select class="field" id="${id}" aria-label="Where it works" style="flex:0 1 220px">${Object.entries(SCOPE).map(([v, n]) => `<option value="${v}" ${v === scope ? 'selected' : ''}>${n}</option>`).join('')}</select>`);
const scopeOf = (id) => ($('#' + id) ? $('#' + id).value : 'global');
const agentTag = (a) => (S.route.wid === 'zero' ? '' : a.scope === 'global' ? 'Every workspace' : 'This workspace');
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

/* The agents of the shown workspace, for the pickers. Asked again when the workspace changes. */
async function agentList(fresh) {
  if (fresh || !AG.list || AG.wid !== S.route.wid) { AG.wid = S.route.wid; AG.list = await api(apath()); }
  return AG.list;
}
/* Send a file as the raw body, the way the API takes uploads. */
async function sendFile(path, file, more = '') {
  const res = await fetch(`/api${path}?name=${encodeURIComponent(file.name)}${more}`, { method: 'POST', headers: { 'X-Swim': '1' }, body: file });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}
const filePick = (id, label, accept) => `<label class="outline pfile">${label}<input type="file" id="${id}" accept="${accept}" hidden></label>`;
function onFile(id, fn) {
  $('#' + id).onchange = () => { const f = $('#' + id).files[0]; $('#' + id).value = ''; if (f) guard(() => fn(f)); };
}

/* ------------------------------------------------------------- the list
   Drawn in the Agents tab of Preferences (prefs.js), under the main agent's own settings. */
async function agentsPart() {
  const wid = S.route.wid, d = await agentList(true);
  if (S.route.page !== 'wsadmin' || S.route.wid !== wid || !$('#specialists')) return;   /* the owner moved on while it loaded */
  $('#specialists').innerHTML = d.agents.length ? d.agents.map((a) => `<button class="row" data-go="${base()}/agents/${a.id}">
      <span class="from">${Life.face(a.name, { size: 24 })}<span class="nm">${esc(a.name)}</span>${lessonCount(a.id)}</span>
      <span class="text"><span class="preview">${esc(a.description)}</span></span>
      <span class="cond">${plural(a.skills, 'skill')}</span><span class="cond" style="flex:0 0 120px;text-align:right">${agentTag(a)}</span></button>`).join('')
    : `<div class="note" style="padding:0 14px">No specialist yet. ${esc(agentName())} does everything. Hire one for a kind of work you want done your way every time: it keeps its own skills, asks for your feedback, and writes down what it learns.</div>`;
  /* Zero's general agents not hired here: as they are, or adapted (a first thread where each rewrites its brief for this project). */
  if (d.hireable.length) $('#specialists').insertAdjacentHTML('beforeend', `<h2 style="padding-top:20px">Hire from Zero</h2>
    <div>${d.hireable.map((a) => `<div class="line"><span class="on agent">${Life.face(a.name, { size: 24 })}${esc(a.name)}</span><span style="flex:3 1 0">${esc(a.description)}</span>
      <span class="cond">${plural(a.skills, 'skill')}</span><button class="fix" data-hire="${esc(a.id)}">Hire</button><button class="fix" data-hire="${esc(a.id)}" data-adapt="1" style="flex-basis:auto">Hire and adapt</button></div>`).join('')}</div>
    <div class="note">Your general specialists, kept in Zero. Hire one as it is, or adapted: it first reads this project and rewrites its brief for it. Either way it stays one agent: its skills, cheatsheet and habits are the same in every workspace that hired it.</div>`);
  $('#specialists').querySelectorAll('[data-hire]').forEach((b) => {
    b.onclick = () => guard(async () => {
      const a = await api(`/ws/${wid}/agents/${b.dataset.hire}/hire`, 'POST', { adapt: !!b.dataset.adapt });
      AG.list = null;
      if (a.adapt_thread) go(`${base()}/t/${a.adapt_thread}`); else await agentsPart();
    });
  });
  skillsCatalog(d.library);
}

/* ------------------------------------------------------------ its calendar
   What keeps an agent running without being asked: its events on Swim's calendar (fired back to it as
   messages, removed with it; a series shows its rule and its next date) and the habits of its threads. Shown on its page and on its setup card. */
const nextTime = (e) => (e.says ? `${e.says}, next ${e.next.replace('T', ' ')}` : e.next.replace('T', ' '));
function clockHTML(c, aid) {
  const ev = c.events.map((e) => `<div class="line"><span class="on">${esc(e.title)}</span><span style="flex:2 1 0" title="${esc(e.note)}">${esc(nextTime(e))}</span>
    ${e.thread ? `<a class="cond fix" href="${base()}/t/${esc(e.thread)}">Its thread</a>` : ''}</div>`).join('');
  const hb = c.habits.map((h) => `<div class="line"><span class="on">${esc(h.title)}</span><span style="flex:2 1 0">when ${esc(h.when)}: ${esc(h.what)}</span>
    <span class="cond fix">${h.on ? 'On' : 'Off'}</span></div>`).join('');
  return `${ev || '<div class="note">No event on the calendar.</div>'}${hb || '<div class="note">No habit.</div>'}`;
}

/* ---------------------------------------------------------- new, import */
/* The model the setup turn runs on: those the workspace can reach. Afterwards the agent works on the workspace's. */
function setupModels() {
  const w = ws(), m = (w && w.models) || S.models || { sources: [] }, seen = new Set(), out = [];
  m.sources.forEach((src) => src.models.forEach((x) => { if (!seen.has(x.id)) { seen.add(x.id); out.push(x); } }));
  const pick = inherited() || (out[0] || {}).id || '';
  return `<label class="inline" style="gap:8px"><span class="note">Set up on</span><select class="field" id="asetup" aria-label="Model of the setup" style="flex:0 1 220px">
    <option value="" ${pick ? '' : 'selected'}>Auto</option>${out.map((x) => `<option value="${esc(x.id)}" ${x.id === pick ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select></label>`;
}
function agentNew() {
  $('#main').innerHTML = `<div class="page stack" style="max-width:760px"><div class="head" style="padding-bottom:8px"><button data-go="${base()}/admin/agents" data-back data-layer="ctrl" data-key="Backspace">Back to agents</button></div>
    <h1>New agent</h1>
    <form class="stack" id="newagent">
      <div class="inline"><input class="field" id="aname" placeholder="Name, for example Copy editor" aria-label="Name" required>${scopeSelect('ascope', 'workspace')}</div>
      <input class="field" id="adesc" placeholder="What it is hired for, in one line" aria-label="Description">
      <textarea class="field" id="abrief" style="min-height:28vh" placeholder="Its brief: how it should work, what a good result looks like. A few lines are enough to start: it learns the rest from your feedback." aria-label="Brief"></textarea>
      <div class="inline"><button class="pill">Hire</button>${setupModels()}</div>
      <div class="note">Once hired, it reads its brief in a first thread and sets itself up: an event on the calendar for each "every…", a habit to approve for each "whenever…", its cheatsheet. That turn runs on the model above; its later work on the workspace's. You give it skills on its page. You can also ask Main: "make me an agent that reviews copy".</div>
    </form></div>`;
  $('#newagent').onsubmit = (e) => {
    e.preventDefault();
    guard(async () => {
      const a = await api(apath(), 'POST', { name: $('#aname').value, description: $('#adesc').value, instructions: $('#abrief').value, scope: scopeOf('ascope'), setup_model: $('#asetup').value });
      AG.list = null; go(a.setup_thread ? `${base()}/t/${a.setup_thread}` : `${base()}/agents/${a.id}`);
    });
  };
  $('#aname').focus();
}
async function agentImport() {
  const wid = S.route.wid, d = await agentList(true);
  if (S.route.page !== 'agents' || S.route.arg !== 'import' || S.route.wid !== wid) return;
  const found = d.importable.filter((x) => !x.have);
  $('#main').innerHTML = `<div class="page stack" style="max-width:760px"><div class="head" style="padding-bottom:8px"><button data-go="${base()}/admin/agents" data-back data-layer="ctrl" data-key="Backspace">Back to agents</button></div>
    <h1>Import agents</h1>
    <div class="inline"><span>They will work in</span>${scopeSelect('iscope', 'global') || '<span class="on">every workspace</span>'}</div>
    <section class="stack"><h2>From Claude Code</h2>
      ${found.length ? `<form id="fromclaude" class="stack"><div>${found.map((x, i) => `<label class="line" style="cursor:pointer"><span class="fix"><input type="checkbox" name="pick" value="${i}"></span><span class="on">${esc(x.name)}</span><span style="flex:3 1 0">${esc(x.description)}</span></label>`).join('')}</div>
        <div class="inline"><button class="pill">Import the ticked ones</button><span class="note">Swim takes a copy, which is yours to change. The original stays where it is.</span></div></form>`
    : `<div class="note">${d.importable.length ? 'Every Claude Code agent on this computer is already here.' : 'No Claude Code agent found on this computer or in this folder (.claude/agents).'}</div>`}</section>
    <section class="stack"><h2>From a file or an address</h2>
      <form class="inline" id="fromurl"><input class="field" id="iurl" placeholder="Address of an agent's markdown file or zip" aria-label="Address of an agent" style="flex-grow:3"><button class="pill">Import</button>${filePick('ifile', 'Choose a file', '.md,.zip')}</form>
      <div class="note">A markdown file in Claude Code's agent format becomes the agent's brief. A zip of a whole agent folder brings its skills and what it had learned.</div></section></div>`;
  const done = (got) => { AG.list = null; go(got.length === 1 ? `${base()}/agents/${got[0].id}` : `${base()}/admin/agents`); };
  if ($('#fromclaude')) $('#fromclaude').onsubmit = (e) => {
    e.preventDefault();
    guard(async () => {
      const paths = [...document.querySelectorAll('[name="pick"]:checked')].map((c) => found[+c.value].path);
      if (paths.length) done(await api(`${apath()}/import`, 'POST', { paths, scope: scopeOf('iscope') }));
    });
  };
  $('#fromurl').onsubmit = (e) => { e.preventDefault(); guard(async () => done(await api(`${apath()}/import`, 'POST', { url: $('#iurl').value, scope: scopeOf('iscope') }))); };
  onFile('ifile', async (f) => done([await sendFile(`${apath()}/upload`, f, `&scope=${scopeOf('iscope')}`)]));
}

/* ------------------------------------------------------------ one agent */
function agentModels(model) {
  const w = ws(), m = (w && w.models) || S.models || { sources: [] }, seen = new Set(), out = [];
  m.sources.forEach((src) => src.models.forEach((x) => { if (!seen.has(x.id)) { seen.add(x.id); out.push(x); } }));
  if (model && !seen.has(model)) out.unshift({ id: model, name: model });
  return `<select class="field" id="amodel" aria-label="Model" style="flex:0 1 220px"><option value="">The workspace's model</option>${out.map((x) => `<option value="${esc(x.id)}" ${x.id === model ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select>`;
}
const noteLinks = (files, here) => files.map((f) => `<button class="link" data-note="${esc(f.name)}" ${here ? 'data-here="1"' : ''}>${esc(f.name)}</button>`).join('');

/* What it spends and what it leaves waiting for the owner (budget.py). */
function budgetHTML(a) {
  const b = a.budget;
  if (!b) return '';
  const w = b.week, n = b.cards.reduce((s, c) => s + c.count, 0);
  const link = (x) => `<a href="#/w/${esc(x.workspace)}/t/${esc(x.thread)}">${esc(x.title)}</a>`;
  const lefts = Object.entries(b.left).map(([k, v]) => `${v} % of the ${esc(k)} window`).join(', ');
  return `<section class="stack"><h2>Budget</h2><div>
      <div class="line"><span class="on">Last 7 days</span><span>$${w.usd.toFixed(2)} over ${plural(w.runs, 'run')}${w.before ? `, $${w.before.toFixed(2)} the week before` : ''}</span></div>
      <div class="line"><span class="on">Waiting for you</span><span>${n ? `${n} ${n === 1 ? 'email or message' : 'emails or messages'} to send: ${b.cards.map((c) => `${link(c)} (${c.count})`).join(', ')}` : 'Nothing to send'}</span></div>
      ${b.held.length ? `<div class="line"><span class="on">Held</span><span>${b.held.map((h) => `${link(h)}, since ${when(h.since)}`).join(', ')}: less than ${b.reserve} % of the ${esc(b.held[0].window)} window is left</span></div>` : ''}
    </div><div class="note">Cost is what the tokens would cost on the API: on a subscription, a measure of size. ${lefts ? `Left of the subscription now: ${lefts}. ` : ''}${esc(a.name)}'s own turns wait while less than ${b.reserve} % is left, kept for you (Settings → Agents); what you send it always runs.</div></section>`;
}

/* Its threads where only agents talk (store.quiet in swim/store.py): out of the owner's lists until they need them, so
   listed here, the one that needs the owner marked. */
function bgThreads(a) {
  const rows = a.background || [];
  if (!rows.length) return '';
  return `<section class="stack"><h2>Background threads</h2><div>${rows.map((t) => `<div class="line"><button class="link on" data-go="${threadAt(t)}" style="text-align:left">${esc(t.title)}</button>
      <span class="cond fix">${t.needs_you ? 'Needs you · ' : ''}${when(t.updated)}</span></div>`).join('')}</div>
    <div class="note">Where ${esc(a.name)} works with other agents. They stay out of your lists and show there only when they need you.</div></section>`;
}

async function agentPage(aid) {
  const wid = S.route.wid;
  let a;
  try { a = await api(`${apath()}/${encodeURIComponent(aid)}`); } catch (err) { if (err.status === 404) return go(`${base()}/admin/agents`); throw err; }
  const lib = (await agentList()).library.filter((s) => !a.skills.some((k) => k.id === s.id));
  if (S.route.page !== 'agents' || S.route.arg !== aid || S.route.wid !== wid) return;
  const path = `${apath()}/${a.id}`;
  $('#main').innerHTML = `<div class="page stack" style="max-width:860px">
    <div class="head" style="padding-bottom:8px"><button data-go="${base()}/admin/agents" data-back data-layer="ctrl" data-key="Backspace">Back to agents</button>
      <div class="inline"><button id="fire">Remove</button><button class="pill" id="brief" data-layer="ctrl" data-key="n">Start a thread</button></div></div>
    <h1 class="inline" style="gap:12px">${Life.face(a.name, { size: 32 })}<span>${esc(a.name)}</span></h1>
    <form class="stack" id="edit">
      <div class="inline"><input class="field" id="adesc" value="${esc(a.description)}" placeholder="What it is hired for, in one line" aria-label="Description" style="flex-grow:3">${scopeSelect('ascope', a.scope)}${agentModels(a.model)}</div>
      ${a.here && a.here.brief ? `<section class="stack"><h2>Brief for ${esc(ws().name)}</h2><textarea class="field" id="aherebrief" style="min-height:22vh" aria-label="Brief for this workspace">${esc(a.here.brief)}</textarea>
        <div class="note">${esc(a.name)} works from this brief here, adapted from its general one below. Empty it to go back to the general one.</div></section>` : ''}
      <section class="stack"><h2>${a.here && a.here.brief ? 'General brief' : 'Brief'}</h2><textarea class="field" id="abrief" style="min-height:22vh" aria-label="Brief">${esc(a.instructions)}</textarea></section>
      <section class="stack"><h2>Cheatsheet</h2><textarea class="field" id="asheet" style="min-height:22vh" aria-label="Cheatsheet" placeholder="Empty. ${esc(a.name)} writes it on its first piece of work.">${esc(a.cheatsheet)}</textarea>
        <div class="note">The page ${esc(a.name)} writes for itself and reads on every turn: how you like the work done. You can correct it here.</div></section>
      <div class="inline"><button class="pill" id="asave">Save</button>${a.here ? `<button type="button" id="adapt">${a.here.brief ? 'Adapt again' : `Adapt to ${esc(ws().name)}`}</button><button type="button" id="letgo">Let go from ${esc(ws().name)}</button>` : ''}</div>
    </form>
    ${lessonsSection(a)}
    ${budgetHTML(a)}
    <section class="stack"><h2>Its calendar</h2><div>${clockHTML(a.clock, a.id)}</div>
      <div class="note">Its events come back to it as messages when they are due; its habits run when you turned them on. Removing ${esc(a.name)} removes them too.</div></section>
    ${bgThreads(a)}
    <section class="stack"><h2>Scratchpad</h2>${a.scratchpad ? `<div class="hist" style="padding:0"><div class="body">${md(a.scratchpad)}</div></div>` : `<div class="note">Empty. ${esc(a.name)} writes what it notices here, and reads it on every turn.</div>`}</section>
    <section class="stack"><h2>Journal</h2>${a.journal ? `<details><summary class="note">${plural(a.journal.trim().split('\n').length, 'line')}, the last: ${esc(a.journal.trim().split('\n').pop().replace(/^- /, ''))}</summary><div class="hist" style="padding:0"><div class="body">${md(a.journal.trim().split('\n').reverse().join('\n'))}</div></div></details>` : `<div class="note">Empty. Swim writes a line here after each of its turns, so it knows what it already did.</div>`}</section>
    <section class="stack"><h2>Skills</h2>
      <div>${a.skills.map((s) => `<div class="line"><button class="link on" data-skill="${esc(s.path)}" style="text-align:left">${esc(s.name)}</button><span style="flex:3 1 0">${esc(s.description)}</span>
        <span class="cond fix">${s.update ? '<span title="Changed in its repo, and you changed it here: nothing was overwritten">Update waiting · </span>' : ''}${s.source ? `<a href="${esc(s.source)}" target="_blank" rel="noopener" title="${esc(s.source)}">Source</a>` : ''}</span><button class="fix" data-drop="${esc(s.id)}" aria-label="Take ${esc(s.name)} off ${esc(a.name)}'s skills" title="It stays in the library">Remove</button></div>`).join('')}</div>
      <form class="inline" id="addskill"><input class="field" id="skillurl" placeholder="Address of a SKILL.md, a GitHub folder or a zip" aria-label="Address of a skill" style="flex-grow:3"><button class="pill">Add</button>${filePick('skillfile', 'Upload', '.md,.zip')}
        ${lib.length ? `<select class="field" id="adopt" aria-label="Add from the library" style="flex:0 1 220px"><option value="">Add from the library…</option>${lib.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('')}</select>` : ''}</form>
      <div class="note">${esc(a.name)} picks the one that matches each piece of work and follows it; you can call one too, with /its-id. They live in the library, shared with you and the other agents: ${esc(a.name)} improves them there as you give it feedback, and Undo below takes a change back. A skill added here goes to the library too.</div></section>
    <section class="stack"><h2>Notes</h2>
      ${a.notes.length ? `<div class="inline" style="gap:6px 18px">${noteLinks(a.notes.map((f) => ({ name: 'notes/' + f.name })))}</div>` : `<div class="note">None yet. It writes down your feedback, examples of work you liked, and how you want things delivered.</div>`}
      ${a.here ? `<h2 style="padding-top:8px">About ${esc(ws().name)}</h2>
        ${a.here.cheatsheet ? `<div class="hist" style="padding:0"><div class="body">${md(a.here.cheatsheet)}</div></div>` : ''}
        ${a.here.notes.length ? `<div class="inline" style="gap:6px 18px">${noteLinks(a.here.notes.map((f) => ({ name: 'notes/' + f.name })), true)}</div>` : ''}
        <div class="note">${esc(a.name)} works in every workspace. What it learns about this project stays in this project${a.here.cheatsheet || a.here.notes.length ? '' : ': nothing yet'}.</div>` : ''}
      <div id="shown"></div></section>
    <section class="stack"><h2>What it changed</h2>
      <div>${a.history.map((h) => `<div class="line"><span class="cond fix" style="flex:0 0 110px">${when(h.at)}</span><span>${esc(h.what)}</span><span class="cond" title="${esc(h.files.join(', '))}">${esc(h.files.slice(0, 3).join(', '))}${h.files.length > 3 ? ` and ${h.files.length - 3} more` : ''}${h.where === 'here' ? ' (this project)' : h.where.startsWith('skill:') ? ' (library)' : ''}</span>
        <button class="fix" data-undo="${h.id}" data-where="${h.where}">Undo</button></div>`).join('')}</div>
      <div class="note">Every change to ${esc(a.name)}'s folder and its skills, by you, by itself or by another agent that shares a skill. Undo takes one back.</div></section></div>`;
  const again = () => agentPage(aid);
  $('#edit').onsubmit = (e) => {
    e.preventDefault();
    guard(async () => {
      const changes = { description: $('#adesc').value, model: $('#amodel').value, instructions: $('#abrief').value };
      if ($('#asheet').value.trim() !== a.cheatsheet) changes.cheatsheet = $('#asheet').value;
      if ($('#ascope') && $('#ascope').value !== a.scope) changes.scope = $('#ascope').value;
      if ($('#aherebrief')) changes.here_brief = $('#aherebrief').value;
      await api(path, 'PATCH', changes); AG.list = null; await again();
    });
  };
  $('#brief').onclick = () => { F.agent = a.id; go(`${base()}/new`); };
  if ($('#adapt')) $('#adapt').onclick = () => guard(async () => { go(`${base()}/t/${(await api(`${path}/hire`, 'POST', { adapt: true })).adapt_thread}`); });
  if ($('#letgo')) $('#letgo').onclick = () => guard(async () => {
    if (!confirm(`Let ${a.name} go from ${ws().name}? It stays in Zero and in the other workspaces, and what it learned here is kept for if you hire it again.`)) return;
    await api(`${path}/hire`, 'DELETE'); AG.list = null; go(`${base()}/admin/agents`);
  });
  $('#fire').onclick = () => guard(async () => {
    if (!confirm(`Remove ${a.name}${a.scope === 'global' && wid !== 'zero' ? ' from every workspace' : ''}? What it learned goes with it; its skills stay in the library.`)) return;
    await api(path, 'DELETE'); AG.list = null; go(`${base()}/admin/agents`);
  });
  $('#addskill').onsubmit = (e) => { e.preventDefault(); guard(async () => { await api(`${path}/skills`, 'POST', { url: $('#skillurl').value }); await again(); }); };
  onFile('skillfile', async (f) => { await sendFile(`${path}/skills/upload`, f); await again(); });
  if ($('#adopt')) $('#adopt').onchange = () => guard(async () => { if ($('#adopt').value) { await api(`${path}/skills`, 'POST', { adopt: $('#adopt').value }); await again(); } });
  $('#main').querySelectorAll('[data-drop]').forEach((b) => {
    b.onclick = () => guard(async () => { if (confirm(`Take ${b.dataset.drop} off ${a.name}'s skills? It stays in the library.`)) { await api(`${path}/skills/${b.dataset.drop}`, 'DELETE'); await again(); } });
  });
  lessonsBind(a);
  $('#main').querySelectorAll('[data-undo]').forEach((b) => {
    b.onclick = () => guard(async () => { await api(`${path}/undo`, 'POST', { id: b.dataset.undo, where: b.dataset.where }); await again(); });
  });
  $('#main').querySelectorAll('[data-note], [data-skill]').forEach((b) => {
    b.onclick = () => guard(async () => {
      const f = b.dataset.skill ? await api(`/ws/${wid}/skills/file?path=${encodeURIComponent(b.dataset.skill)}`)
        : await api(`${path}/file?name=${encodeURIComponent(b.dataset.note)}${b.dataset.here ? '&here=true' : ''}`);
      $('#shown').innerHTML = `<div class="hist" style="padding:12px 0 0"><div class="top"><span class="on">${esc(f.name)}</span></div><div class="body">${md(f.text.replace(/^---\n[\s\S]*?\n---\n/, ''))}</div></div>`;
      $('#shown').scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    });
  });
}

/* ----------------------------------------------------- who a thread is with
   On the new-thread page: the main agent, or one of the specialists. A sub-thread stays with its parent's agent. */
async function agentPicker() {
  const box = $('#withwho'), wid = S.route.wid;
  if (!box) return;
  const d = await agentList();
  if (!$('#withwho') || S.route.wid !== wid || S.route.page !== 'new') return;
  if (F.agent && !d.agents.some((a) => a.id === F.agent)) F.agent = '';
  const who = [{ id: '', name: agentName(), description: 'The workspace\'s main agent' }, ...d.agents];
  const cur = who.find((a) => a.id === (F.agent || ''));
  $('#withwho').innerHTML = d.agents.length ? `<div class="inline" role="radiogroup" aria-label="Who the thread is with" style="gap:8px">${who.map((a) => `<button type="button" role="radio" aria-checked="${a === cur}" class="${a === cur ? 'pill' : 'outline'}" data-with="${esc(a.id)}" title="${esc(a.description)}" style="display:inline-flex;align-items:center;gap:8px">${Life.face(a.name, { size: 18 })}${esc(a.name)}</button>`).join('')}</div>
    <div class="note" style="padding-top:12px">${cur.id ? `${esc(cur.name)} answers here${cur.description ? ': ' + esc(cur.description.replace(/\.$/, '')) : ''}. It will ask for your feedback, and learn from it.` : `${esc(agentName())} answers here, with a plan when the work has several steps.`}</div>`
    : `<div class="mu">Say what you want. ${esc(agentName())} answers here, with a plan when the work has several steps.</div>`;
  $('#withwho').querySelectorAll('[data-with]').forEach((b) => { b.onclick = () => { F.agent = b.dataset.with; agentPicker(); $('#say').focus(); }; });
}
