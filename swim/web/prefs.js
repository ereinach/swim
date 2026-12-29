'use strict';

/* --------------------------------------------------------- preferences
   One page per workspace, in tabs. Zero's is Settings: Zero is the global level, where apps, connections and keys
   are connected, and where the permission mode, model and tool preferences are the defaults of every workspace.
   Another workspace takes from Zero: it ticks what it uses, overrides a default, and adds what is its own.
   Nothing goes from a workspace up to Zero. Each tab is [id, label, html(w, zero), bind(w, zero, c)].
   The Access tab is access.js. */
const PREF_TABS = [
  ['general', 'General', generalTab, bindGeneral],
  ['agents', 'Agents', agentsTab, bindAgents],
  ['principles', 'Principles', principlesTab, principlesBind],   /* knowledge.js */
  ['access', 'Access', accessTab, bindAccess],
  ['mail', 'Mail & calls', mailTab, bindMail],
  ['screens', 'Screens', screensTab, screensBind],   /* screens.js: only in Zero, the desktop app's windows on this computer's screens */
  ['habits', 'Habits', () => habitsHTML(), (w) => habitsBind(w)],
  ['guardian', 'Guardian', (w, zero) => guardianPrefs(w) + (zero ? dayPrefs(w) : ''), (w, zero, c) => { guardianBind(c.save); if (zero) dayPrefsBind(c.save); }],   /* guardian.js, day.js */
  ['danger', 'Danger zone', dangerTab, bindDanger],   /* not in Zero, which cannot be renamed or removed */
];
const settingsTab = (tab) => `#/w/zero/admin/${tab}`;

function wsAdmin() {
  const w = ws(), zero = w.id === 'zero', path = `/ws/${w.id}`;
  /* a project has no settings of its own (projects.js): its name, Graduate and Remove, the rest is Zero's */
  const tabs = PREF_TABS.filter(([id]) => (w.under ? id === 'danger' : !(zero && id === 'danger') && !(!zero && id === 'screens') && !(id === 'principles' && !partOn(w, 'principles'))));
  const [tab, , html, bind] = tabs.find((t) => t[0] === S.route.arg) || tabs[0];
  const has = (list, v) => (w[list] || []).includes(v);
  const again = async () => { await load(); chrome(); wsAdmin(); };
  const c = {
    path, again, has,
    save: (body) => guard(async () => { await api(path, 'PATCH', body); CMD.lists = {}; await again(); }),
    /* a part (store.PARTS) is on until switched off: ticked unless in `off` */
    part: (v, a, b) => `<label class="line check"><input class="fix" type="checkbox" data-part value="${esc(v)}" ${has('off', v) ? '' : 'checked'}><span class="on">${a}</span><span class="mu" style="flex-grow:3">${b}</span></label>`,
    toggle: (list, v, a, b, off) => `<label class="line check"><input class="fix" type="checkbox" data-toggle="${list}" value="${esc(v)}" ${has(list, v) ? 'checked' : ''} ${off ? 'disabled' : ''}><span class="on">${a}</span><span class="mu" style="flex-grow:3">${b}</span></label>`,
  };
  $('#main').innerHTML = `<div class="page gap${zero && tab === 'access' ? ' wide' : ''}">
    <header class="stack" style="gap:12px"><h1>${zero ? 'Settings' : 'Preferences'}</h1>
      <div class="mu">${w.under ? projectNote(w) : zero ? 'Zero\'s preferences, and what every workspace starts from.' : `For ${esc(w.name)} only. It takes from <a href="${settingsTab(tab)}">Settings</a>, which are Zero's, what it ticks here.`}</div>
      <nav class="ptabs" role="tablist">${tabs.map(([id, label]) => `<button role="tab" aria-selected="${id === tab}" class="${id === tab ? 'on' : ''}" data-go="${base()}/admin/${id}">${label}${id === 'agents' ? lessonCount() : ''}</button>`).join('')}</nav></header>
    ${html(w, zero, c)}</div>`;
  $('#main').querySelectorAll('[data-toggle]').forEach((box) => { box.onchange = () => {
    const list = box.dataset.toggle;
    c.save({ [list]: [...$('#main').querySelectorAll(`[data-toggle="${list}"]:checked`)].map((x) => x.value) });
  }; });
  $('#main').querySelectorAll('[data-part]').forEach((box) => { box.onchange = () => {
    c.save({ off: [...$('#main').querySelectorAll('[data-part]')].filter((x) => !x.checked).map((x) => x.value) });
  }; });
  bind(w, zero, c);
}

/* ---------------------------------------------------------------- danger zone */
/* The name, the slug (the workspace's id, applied when Swim restarts: rename.py) and removing it. */
function dangerTab(w) {
  return `<section class="stack"><h2>Name and slug</h2><div>
      <div class="line"><span class="on">Name</span><span style="overflow:visible;flex-grow:2"><input class="field" id="wname" aria-label="Workspace name" value="${esc(w.name)}"></span></div>
      <div class="line"><span class="on">Slug</span><span style="overflow:visible;flex-grow:2"><input class="field" id="wslug" aria-label="Workspace slug" value="${esc(w.rename || w.id)}" spellcheck="false" autocapitalize="off"></span></div></div>
      ${w.rename ? `<div class="inline"><span class="note">The slug becomes <code>${esc(w.rename)}</code> when Swim restarts. It waits while a thread here is running.</span><button class="pill" id="wslugnow">Restart now</button><button id="wslugno">Cancel</button></div>` : ''}
      <div class="note">The name is what you see everywhere. The slug is the workspace's id: in its addresses, its threads, its records, and in what Zero keeps about it (people, time). A new slug is applied when Swim restarts, before anything else runs, so nothing is half-renamed. Lowercase letters and digits, with dashes between words.</div></section>
    ${projectSection(w)}
    <section class="stack"><h2>Remove</h2>
      <div class="inline"><button class="adv" id="forget">Remove this workspace</button><span class="note">Swim forgets it. The folder and its history stay on disk, and adding the folder again brings it back.</span></div></section>`;
}
function bindDanger(w, zero, c) {
  const { path, save, again } = c;
  $('#wname').onchange = () => { const name = $('#wname').value.trim(); if (name) save({ name }); };
  const slug = (v) => guard(async () => { await api(`${path}/slug`, 'PUT', { slug: v }); await again(); });
  $('#wslug').onchange = () => slug($('#wslug').value.trim());
  if (w.rename) {
    $('#wslugno').onclick = () => slug('');
    $('#wslugnow').onclick = () => guard(async () => {   /* restart, then follow the workspace to its new address */
      const to = w.rename;
      $('#wslugnow').disabled = true; $('#wslugnow').textContent = 'Restarting';
      await api('/restart', 'POST');
      for (let i = 0; i < 30; i++) {
        await new Promise((ok) => setTimeout(ok, 1000));
        const s = await api('/state').catch(() => null);
        if (!s) continue;
        location.hash = s.workspaces.some((x) => x.id === to) ? `#/w/${encodeURIComponent(to)}/admin/danger` : location.hash;
        return location.reload();
      }
    });
  }
  projectBind(w, c);   /* projects.js */
  $('#forget').onclick = () => guard(async () => { if (!confirm('Forget this workspace? Its folder is kept.')) return; await api(path, 'DELETE'); await load(); go('#/w/zero/admin'); });
}

/* ---------------------------------------------------------------- general */
/* The palette as Preferences shows it: [token, label]. Each is derived from the workspace's main colour in applyTheme. */
const PALETTE = [['fill', 'Main'], ['ac', 'Accent'], ['fg', 'Text'], ['soft', 'Soft text'], ['mu', 'Muted'], ['faint', 'Faint'],
  ['frame', 'Frame'], ['line', 'Line'], ['tint', 'Tint'], ['bg', 'Background'], ['advsoft', 'Undoable'], ['adv', 'Destructive']];
function generalTab(w, zero, c) {
  const list = w.resources || [];
  return `<section class="stack"><h2>Workspace</h2><div>
      <div class="line"><span class="on">Name</span><span style="flex-grow:2">${esc(w.name)}</span>${zero ? '' : `<button class="fix" data-go="${base()}/admin/danger">Change</button>`}</div>
      <div class="line"><span class="on">Agent</span><span style="flex-grow:2">${zero ? 'Zero' : `<input class="field" id="aname" value="${esc(w.agent_name || '')}" placeholder="${esc(w.agent_name || '')}" aria-label="Name of this workspace's main agent" maxlength="30">`}</span></div>
      <div class="line"><span class="on">Folder</span><span class="mu" style="flex-grow:2">${esc(w.path)}</span></div></div>
      ${zero ? '<div class="note">Zero is workspace 00. It lives inside Swim and is always there: its name is fixed and it cannot be removed.</div>' : '<div class="inline"><button class="outline" id="wsetup">Set up from the folder</button><span class="note">The agent reads the README and the project\'s files in a new thread, writes what it learns to Knowledge, and sets the buttons that start the project.</span></div>'}</section>
    <section class="stack"><h2>Colour</h2>
      <div class="inline">
        <button class="outline" id="wchange" aria-expanded="false">Change</button>
        <div class="palette">${PALETTE.map(([k, label]) => `<i data-k="${k}" style="background:var(--${k})" title="${label}"></i>`).join('')}</div></div>
      <div class="swatches" id="wcolours" style="display:none">
        ${S.bank.map((c) => `<button class="sw" data-colour="${c}" style="background:${c}" aria-label="Colour ${c}" title="${c}"></button>`).join('')}
        <label class="sw custom" title="Any colour"><input type="color" id="wcolour" aria-label="Any colour" value="${esc(w.colour || '#8A8A8A')}"></label></div>
      <div class="note">Change the main colour, the first one. Swim derives the rest of this workspace's palette from it, for dark and light.</div></section>
    <section class="stack"><h2>Panels</h2><div>
      ${c.toggle('panels', 'tasks', 'Backlog', 'What is not for now: goals, groups and tasks, each with its notes, until it becomes a thread or goes on the calendar')}
      ${c.toggle('panels', 'books', 'Administration', 'The books of a business: invoices and who paid, bills, payments, the tax returns and when each is due')}
      ${c.toggle('panels', 'calendar', 'Calendar', zero ? 'Every calendar of every account, with each workspace\'s events and due tasks in its colour' : 'The week: the Google calendars this workspace takes, whole or by rule, Swim\'s events and the tasks due')}</div>
      <div class="note">A panel is a screen for one kind of job. One that is ticked gets a tab next to Inbox.</div></section>
    ${zero ? '' : `<section class="stack"><h2>Parts</h2><div>
      ${c.part('knowledge', 'Knowledge', 'The knowledge base: what is known about this project, the index of its sources and your bookmarks. Off, its agents are not told of it and the nightly pass indexes nothing')}
      ${c.part('agents', 'Agents', 'The specialists hired here beside the main agent, and the skills library. Off, the main agent is not told of the specialists')}
      ${c.part('principles', 'Principles', 'The rules every agent follows in this workspace, given at the start of every turn')}</div>
      <div class="note">Each is on until you switch it off. Off, its tab is hidden and its agents leave it out; nothing is deleted, and switching it on again brings it all back.</div></section>`}
    <section class="stack"><h2>Resources</h2>
      <div>${list.map((r, i) => `<div class="line"><span class="on">${esc(r.name)}</span><span style="flex-grow:2">${esc(r.location)}</span><button class="fix adv" data-rmres="${i}">Remove</button></div>`).join('') || none('None.')}</div>
      <form class="inline" id="addres"><input class="field" id="rname" placeholder="Name" aria-label="Name" required><input class="field" id="rloc" placeholder="Folder path or URL" aria-label="Location" style="flex-grow:2" required><button class="pill">Add</button></form>
      <div class="note">Things this workspace manages: code repos, servers, sites. The agent is told about them.</div></section>
    ${zero ? `<section class="stack"><h2>Workspaces</h2><div>
      ${wsNested().map((w) => `<div class="line"${w.under ? ' style="padding-left:24px"' : ''}><span class="fix num" style="color:${accent(w.colour)};width:32px">${esc(w.num)}</span><span class="on">${esc(w.name)}${w.under ? ` <span class="mu">· project of ${esc(projectHome(w).name || '')}</span>` : ''}</span><span class="mu" style="flex-grow:3">${esc(w.path)}</span>${w.id === 'zero' ? '<span class="fix" style="width:60px"></span>' : `<button class="fix adv" style="width:60px;text-align:right" data-rm="${w.id}">Remove</button>`}</div>`).join('')}</div>
      <form class="inline" id="add"><input class="field" id="path" placeholder="Folder path, for example ~/Code/lambi" aria-label="Folder path" style="flex-grow:3" required><button type="button" class="outline" id="browse">Browse</button><input class="field" id="name" placeholder="Name (optional)" aria-label="Name"><input class="field" id="agentname" placeholder="Agent (default: name + y)" aria-label="Name of its main agent"><button class="pill">Make a workspace from this</button></form>
      <div class="note">A folder that already holds a project is set up by its agent in a first thread: it reads the README and the project's files, writes what it learns to Knowledge, and sets the buttons that start the project.</div>
      <div class="note">Removing a workspace only makes Swim forget it. The folder and its <code>.swim</code> history stay on disk, and adding the folder again brings it back.</div></section>
    <section class="stack"><h2>Powers</h2><div>
      <div class="line"><span class="on">Sees every project</span><span class="mu" style="flex-grow:2">${S.workspaces.length - 1 ? esc(S.workspaces.filter((x) => x.id !== 'zero').map((x) => x.num + ' ' + x.name).join(', ')) : 'No other project yet'}</span></div>
      <div class="line"><span class="on">Starts threads in any project</span><span class="mu" style="flex-grow:2">That project's agent does the work, on its own branch</span></div></div>
      <div class="note">What only Zero can do. Zero's agent knows every project and its open threads, and reads its folder, knowledge and conversations without asking you. It only reads: a project changes through its own threads, and its keys stay its own.</div>
      <div class="note">Ask the agent here for work that belongs in a project and it starts a thread there. You follow that thread in its project and merge its work there. Each thread links to the other.</div></section>
    <section class="stack"><h2>Quick bar</h2><div>
      <div class="line"><span class="on">Opens with</span><span style="flex-grow:2"><kbd class="keys" id="qkeys">${esc(keysShown(S.settings.preferences.quick_keys || 'Alt+Space'))}</kbd></span><button class="fix" id="qkeyset" aria-describedby="qkeynote">Change</button></div></div>
      <div class="note" id="qkeynote">From any app: a box where you ask Zero, or type to go to a workspace, a thread, a person, a task or a file. Click Change, then press the keys you want, a modifier (⌘ ⌃ ⌥ ⇧) with one key. Esc gives up. If Alfred, Raycast or Spotlight already uses ⌥Space, pick another, such as ⌃Space or ⌘⇧K.</div>
      <div class="note" id="qkeysay" role="status"></div></section>
    <section class="stack"><h2>Claude sign-in</h2><div id="auth"></div></section>
    <section class="stack"><h2>Runtime</h2><div class="inline"><button class="pill" id="restart" data-layer="ctrl" data-key="r">Restart Swim</button><span class="note">Loads changes made to Swim's own backend code. Agents that are working keep going.</span></div><div class="note" id="stale" hidden>The desktop window's own code changed since it was opened, and it still runs the old one: quit Swim and open it again to load it.</div></section>` : ''}`;
}
function bindGeneral(w, zero, c) {
  const { path, save } = c;
  /* The colour shows at once, everywhere, while it is being picked; it is saved when the pick is made.
     Where the accent is the main colour itself, the strip shows it once. */
  const show = (c) => {
    w.colour = c || null; chrome();
    const tile = (k) => $(`.palette [data-k="${k}"]`), same = getComputedStyle(tile('ac')).backgroundColor === getComputedStyle(tile('fill')).backgroundColor;
    tile('ac').style.display = same ? 'none' : '';
    $('#wcolours').querySelectorAll('[data-colour]').forEach((b) => b.classList.toggle('cur', b.dataset.colour.toLowerCase() === (w.colour || '').toLowerCase()));
  };
  show(w.colour);
  $('#wchange').onclick = () => { const box = $('#wcolours'), open = box.style.display === 'none'; box.style.display = open ? '' : 'none'; $('#wchange').setAttribute('aria-expanded', open); };
  $('#wcolours').querySelectorAll('[data-colour]').forEach((b) => { b.onclick = () => { show(b.dataset.colour); save({ colour: b.dataset.colour }); }; });
  $('#wcolour').oninput = () => show($('#wcolour').value);
  $('#wcolour').onchange = () => save({ colour: $('#wcolour').value });
  if ($('#wsetup')) $('#wsetup').onclick = () => guard(async () => { $('#wsetup').disabled = true; const r = await api(`${path}/setup`, 'POST'); go(`#/w/${w.id}/t/${r.thread}`); });
  const list = w.resources || [];
  $('#main').querySelectorAll('[data-rmres]').forEach((b) => { b.onclick = () => save({ resources: list.filter((_, i) => i !== +b.dataset.rmres) }); });
  if ($('#aname')) $('#aname').onchange = () => save({ agent_name: $('#aname').value.trim() });   /* empty goes back to the default */
  $('#addres').onsubmit = (e) => { e.preventDefault(); save({ resources: [...list, { name: $('#rname').value.trim(), location: $('#rloc').value.trim() }] }); };
  if (!zero) return;
  $('#add').onsubmit = (e) => { e.preventDefault(); guard(async () => { const w = await api('/workspaces', 'POST', { path: $('#path').value, name: $('#name').value, agent_name: $('#agentname').value }); await load(); go(w.setup ? `#/w/${w.id}/t/${w.setup}` : `#/w/${w.id}`); }); };
  /* Folder picker: Swim's explorer (explorer.js), in the desktop window and a browser alike: it lists the folders of the
     machine Swim runs on, the one a workspace's folder must be on. */
  $('#browse').onclick = () => guard(async () => {
    const start = $('#path').value.trim();
    const p = await explorerPick(start, { title: 'Choose the project folder' });
    /* The page may have been drawn again while the picker was open: look the fields up now, not before. */
    const field = $('#path');
    if (p && field) { field.value = p; $('#name')?.focus(); }
  });
  $('#main').querySelectorAll('[data-rm]').forEach((b) => { b.onclick = () => guard(async () => { if (!confirm('Forget this workspace? Its folder is kept.')) return; await api(`/ws/${b.dataset.rm}`, 'DELETE'); await c.again(); }); });
  bindQuickKeys();
  refreshSignin();
  window.swimDesktop?.stale?.().then((stale) => { if ($('#stale')) $('#stale').hidden = !stale; }).catch(() => {});
  $('#restart').onclick = () => guard(async () => { await api('/restart', 'POST'); $('#restart').textContent = 'Restarting'; setTimeout(() => location.reload(), 2500); });
}

/* ---------------------------------------------------------- the quick bar's keys */
/* Keys as Electron names them (Alt+Space), and as the Mac writes them (⌥Space). */
const KEY_SIGN = { Command: '⌘', Control: '⌃', Alt: '⌥', Shift: '⇧', Super: '⌘' };
const keysShown = (k) => (MAC ? k.split('+').map((x) => KEY_SIGN[x] || x).join('') : k);
/* A key press as Electron names it: null while only modifiers are held, or for a key it cannot hold. */
function keysOf(e) {
  const c = e.code;
  let key = /^Key[A-Z]$/.test(c) ? c.slice(3) : /^Digit\d$/.test(c) ? c.slice(5) : /^F\d{1,2}$/.test(c) ? c
    : { Space: 'Space', ArrowUp: 'Up', ArrowDown: 'Down', ArrowLeft: 'Left', ArrowRight: 'Right', Enter: 'Enter', Tab: 'Tab',
      Backspace: 'Backspace', Delete: 'Delete', Minus: '-', Equal: '=', BracketLeft: '[', BracketRight: ']', Backslash: '\\',
      Semicolon: ';', Quote: "'", Comma: ',', Period: '.', Slash: '/', Backquote: '`' }[c];
  if (!key) return null;
  const mods = [e.metaKey && (MAC ? 'Command' : 'Super'), e.ctrlKey && 'Control', e.altKey && 'Alt', e.shiftKey && 'Shift'].filter(Boolean);
  if (!mods.length && !/^F\d/.test(key)) return null;
  return [...mods, key].join('+');
}
function bindQuickKeys() {
  const b = $('#qkeyset'), say = (t) => { $('#qkeysay').textContent = t; };
  if (!b) return;
  const D = window.swimDesktop;
  if (D?.quickHeld) D.quickHeld().then((held) => { if (!held) say('Another app holds these keys: the bar opens from the menu bar icon, "Ask Zero", until you pick others.'); }).catch(() => {});
  else say('The keys work in the desktop app. Here, the bar is at /quick.');
  b.onclick = () => {
    if (b.dataset.on) return;
    b.dataset.on = '1'; b.textContent = 'Press the keys'; $('#qkeys').textContent = '…'; say('');
    const done = () => { window.removeEventListener('keydown', press, true); delete b.dataset.on; b.textContent = 'Change'; };
    const press = (e) => {
      e.preventDefault(); e.stopPropagation();
      if (e.key === 'Escape' && !e.metaKey && !e.ctrlKey && !e.altKey && !e.shiftKey) { done(); $('#qkeys').textContent = keysShown(S.settings.preferences.quick_keys || 'Alt+Space'); return; }
      const keys = keysOf(e);
      if (!keys) return;   /* only modifiers so far, or a key alone */
      done();
      $('#qkeys').textContent = keysShown(keys);
      guard(async () => {
        if (D?.quickKeys) {   /* the desktop app takes them first: another app may hold them */
          const r = await D.quickKeys(keys);
          if (!r.ok) {
            $('#qkeys').textContent = keysShown(S.settings.preferences.quick_keys || 'Alt+Space');
            return say(`Another app holds ${keysShown(keys)}. ${r.keys ? `The bar still opens with ${keysShown(r.keys)}.` : 'Pick other keys.'}`);
          }
        }
        S.settings.preferences = await api('/preferences', 'PUT', { quick_keys: keys });
        say(`The bar now opens with ${keysShown(keys)}.`);
      });
    };
    window.addEventListener('keydown', press, true);
  };
}

/* ----------------------------------------------------------------- agents */
/* What a workspace takes from Zero, the general level. The general specialists and skills are off until
   ticked here, like the address book, Apps, Connections and Keys. */
function generalPrefs(w) {
  const on = new Set(w.general || []);
  const row = (v, a, b) => `<label class="line check"><input class="fix" type="checkbox" data-general value="${esc(v)}" ${on.has(v) ? 'checked' : ''}><span class="on">${a}</span><span class="mu" style="flex-grow:3">${b}</span></label>`;
  const list = (items, kind, empty) => items.map((x) => row(`${kind}:${x.id}`, esc(x.name), esc(x.description || ''))).join('') || none(empty);
  return `<section class="stack"><h2>From Zero</h2><div>
      <label class="line check"><input class="fix" type="checkbox" id="wpeople" ${w.people === true ? 'checked' : ''}><span class="on">People</span><span class="mu" style="flex-grow:3">The address book: agents here can search it and log interactions</span></label></div>
      <h3 class="mu">General specialists</h3><div>${list(S.general.agents, 'agent', 'No general specialist yet.')}</div>
      <h3 class="mu">General skills</h3><div>${list(S.general.skills, 'skill', 'No general skill yet.')}</div>
      <div class="note">What this workspace takes from Zero, kept once for all your workspaces. Each is off in every workspace until you tick it here; a general specialist or skill made or added from a workspace is ticked there. An unticked specialist is not offered here and cannot be handed work, an unticked skill is not in the library here. With People unticked, the agents here neither see nor reach the address book. A change applies from the next turn.</div></section>`;
}

function agentsTab(w, zero) {
  const p = S.settings.preferences;
  const models = zero ? S.models : w.models || S.models;
  return `<section class="stack"><h2>How far the agent goes by itself</h2>${slidersHtml(w, zero)}</section>
    <section class="stack"><h2>Runner and model</h2><div>
${zero ? `      <div class="line"><span class="on">Runs on</span><span style="overflow:visible;flex-grow:2">${runnerSelect('grunner', p.runner || 'claude')}</span></div>
      <div class="line"><span class="on">Model</span><span style="overflow:visible;flex-grow:2">${modelSelect('gmodel', p.model, p.model_source, S.models, DEFAULT_MODEL + ', on what Claude Code finds')}</span>` : `      <div class="line"><span class="on">Runs on</span><span style="overflow:visible;flex-grow:2">${runnerSelect('wrunner', w.runner || '', p.runner || 'claude')}</span></div>
      <div class="line"><span class="on">Model</span><span style="overflow:visible;flex-grow:2">${modelSelect('wmodel', w.model, w.model_source, w.models || S.models, 'From Zero: ' + modelLabel(p.model, p.model_source, w.models || S.models))}</span>`}</div></div>
      ${RUNNER_NOTE}
      <div class="note">${zero ? 'Zero\'s, and the default of every workspace, which can choose its own.' : 'This workspace\'s own choice, or Zero\'s.'} The models listed are the ones within reach: the Claude sign-in, and <code>ANTHROPIC_API_KEY</code> once it is saved under Access${zero ? '' : ' and ticked here, or saved as a key of this workspace'}. On the sign-in, the API key is kept from Main, so it is never billed by mistake.</div>
      ${modelNote(models)}</section>
    <section class="stack"><h2>Tools</h2>${toolPrefs(zero ? null : w)}
      <div class="note">What the agent may use without asking${zero ? ', in Zero and every workspace that does not choose otherwise' : ' here. "Same as everywhere" follows <a href="' + settingsTab('agents') + '">Settings</a>'}. "Always accept" and "Never accept" answers given in a thread are saved here. Tools that are not listed ask the first time they are needed.</div></section>
    ${zero ? `<section class="stack"><h2>Your share of the subscription</h2><div>
      <div class="line"><span class="on">Kept for you</span><span style="overflow:visible;flex-grow:2"><input class="field" id="greserve" type="number" min="0" max="90" step="5" value="${p.agent_reserve ?? 30}" aria-label="Share of each window kept for you, in %" style="width:90px"> % of each window</span></div></div>
      <div class="note">The specialists work on their own clock, on the subscription you use too. While less than this is left of the five-hour or the weekly window, the turns you did not ask for wait, and start by themselves once there is room. What you send them always runs, and a turn that started always finishes. Each one's page shows what it spent.</div></section>
    <section class="stack"><h2>Automated threads</h2><div>
      <div class="line"><span class="on">At a time</span><span style="overflow:visible;flex-grow:2"><input class="field" id="gatonce" type="number" min="0" max="50" value="${p.auto_at_once ?? 1}" aria-label="Automated threads at a time, 0 for no limit" style="width:90px"> (0 for no limit)</span></div></div>
      <div class="note">What the calendar, a habit, H2H or Noctambulist starts, and the turns an agent takes by itself, over every workspace. The others wait in line and start by themselves. What you send always runs at once.</div></section>
    <section class="stack"><h2>The queue</h2><div>
      <div class="line"><span class="on">Memory kept free</span><span style="overflow:visible;flex-grow:2"><input class="field" id="groom" type="number" min="0" step="100" value="${p.agent_room ?? 1000}" aria-label="Memory kept free before another turn starts, in MB" style="width:90px"> MB</span></div>
      <div class="line"><span class="on">Busy above</span><span style="overflow:visible;flex-grow:2"><input class="field" id="gload" type="number" min="0" step="25" value="${p.agent_load ?? 150}" aria-label="Processor load above which another turn waits, in % of the cores" style="width:90px"> % of the processor's cores</span></div></div>
      <div class="note">For a small server. While the machine Swim runs on has less memory than this available, or its load is above this share of its cores (150 %: a load of 12 on 8 cores), and an agent is at work, a new turn is queued instead of started: your messages first, then the oldest. It starts by itself when a turn ends or the machine has room again, and Start now on the thread starts it anyway. A turn that started is never stopped. 0 in either: that one is not looked at. Memory is read on Linux only.</div></section>
    <section class="stack"><h2>Carrying on</h2><div>
      <div class="line"><span class="on">Turns in a row</span><span style="overflow:visible;flex-grow:2"><input class="field" id="gonward" type="number" min="0" max="100" value="${p.onward_turns ?? 10}" aria-label="Turns in a row an agent takes by itself, 0 for none" style="width:90px"> (0: an agent never carries on by itself)</span></div></div>
      <div class="note">When a turn ends with steps of its plan still to do and nothing to ask you, the agent starts the next one by itself, in every workspace. It stops at a card for you, when a turn finishes no step, or after this many turns in a row: the thread then says it stalled. A blocked step waits for you without holding the others, and a failed check is fixed once before you are asked.</div></section>` : generalPrefs(w)}
    ${leftoverSection()}
    ${partOn(w, 'agents') ? `<section class="stack"><div class="head" style="padding-bottom:0"><h2>Specialists</h2>
      <div class="inline"><button data-go="${base()}/agents/import">Import</button><button class="pill" data-go="${base()}/agents/new">New agent</button></div></div><div id="specialists"></div></section>
    <section class="stack"><h2>Skills catalogue</h2><div id="library"></div></section>` : ''}`;
}
function bindAgents(w, zero, c) {
  slidersWire(w, zero, c);
  leftoverDraw().catch(() => { if ($('#leftrows')) $('#leftrows').innerHTML = '<div class="mu">Could not be read.</div>'; });   /* leftover.js */
  if (partOn(w, 'agents')) agentsPart().catch(() => {});   /* agents.js */
  if (zero) {
    const prefs = () => guard(async () => { await api('/preferences', 'PUT', modelValue($('#gmodel'))); await c.again(); });
    $('#gmodel').onchange = prefs;
    $('#grunner').onchange = () => guard(async () => { await api('/preferences', 'PUT', { runner: $('#grunner').value }); await c.again(); });
    $('#gload').onchange = () => guard(async () => { await api('/preferences', 'PUT', { agent_load: Number($('#gload').value) }); await c.again(); });
    $('#groom').onchange = () => guard(async () => { await api('/preferences', 'PUT', { agent_room: Number($('#groom').value) }); await c.again(); });
    $('#greserve').onchange = () => guard(async () => { await api('/preferences', 'PUT', { agent_reserve: Number($('#greserve').value) }); await c.again(); });
    $('#gonward').onchange = () => guard(async () => { await api('/preferences', 'PUT', { onward_turns: Number($('#gonward').value) }); await c.again(); });
    $('#gatonce').onchange = () => guard(async () => { await api('/preferences', 'PUT', { auto_at_once: Number($('#gatonce').value) }); await c.again(); });
    return;
  }
  $('#wmodel').onchange = () => c.save(modelValue($('#wmodel')));
  $('#wrunner').onchange = () => c.save({ runner: $('#wrunner').value });
  $('#main').querySelectorAll('[data-general]').forEach((box) => { box.onchange = () => {
    c.save({ general: [...$('#main').querySelectorAll('[data-general]:checked')].map((x) => x.value) });
  }; });
  $('#wpeople').onchange = () => c.save({ people: $('#wpeople').checked });
}

/* ------------------------------------------------------------ mail & calls */
function mailTab() {
  return `<section class="stack" id="wfilters" hidden></section>
    <section class="stack" id="wrules" hidden></section>
    <section class="stack" id="wroutes" hidden></section>
    <section class="stack" id="wsolicit" hidden></section>
    <section class="stack" id="wsigs" hidden></section>
    <div class="note" id="wmailnone">Nothing here yet. Mail shows once a mailbox is ticked under Access and fetched; call routes are kept in Zero.</div>`;
}
function bindMail(w) {
  const shown = () => { if ($('#wmailnone')) $('#wmailnone').hidden = !$('#wfilters').hidden || !$('#wroutes').hidden || !$('#wsolicit').hidden || !$('#wrules').hidden || !($('#wsigs')?.hidden ?? true); };
  mailFilters(w.id).catch(() => {}).then(shown);   /* mail.js */
  callRoutes(w.id).catch(() => {}).then(shown);   /* calls.js */
  solicitPrefs(w.id).catch(() => {}).then(shown);   /* solicit.js */
  mailRules(w.id).catch(() => {}).then(shown);   /* mailrules.js */
  if (typeof mailSignatures === 'function') mailSignatures(w.id).catch(() => {}).then(shown);   /* mailwriter.js */
}
