/* The skills catalogue, drawn in the Agents page (agents.js): a Library tab, the skills agents can read, grouped by tag and
   filtered by words or a tag, and a Find tab that searches GitHub repos for skills to install. Loaded after agents.js,
   whose helpers (scopeSelect, scopeOf, filePick, onFile, sendFile) it uses. */
'use strict';

const SKC = { tab: 'library', q: '', tag: '', found: null, repo: '', repos: null };
const UNTAGGED = 'other';

function skillsCatalog(library) {
  const box = $('#library'), wid = S.route.wid, again = () => agentsPart();
  if (!box) return;
  const tab = (id, label) => `<button data-tab="${id}" class="${SKC.tab === id ? 'on' : ''}">${label}</button>`;
  box.className = 'cat';
  box.innerHTML = `<div class="tabs">${tab('library', `Library (${library.length})`)}${tab('find', 'Find')}</div><div id="cattab"></div>`;
  box.querySelectorAll('[data-tab]').forEach((b) => { b.onclick = () => { SKC.tab = b.dataset.tab; skillsCatalog(library); }; });
  if (SKC.tab === 'find') return catFind(wid, again);
  const mine = $('#cattab'), words = SKC.q.toLowerCase().split(/\s+/).filter(Boolean);
  const tagsOf = (s) => (s.tags && s.tags.length ? s.tags : [UNTAGGED]);
  const shown = library.filter((s) => (!SKC.tag || tagsOf(s).includes(SKC.tag))
    && words.every((w) => `${s.name} ${s.description} ${s.tags.join(' ')} ${(s.agents || []).join(' ')}`.toLowerCase().includes(w)));
  const count = {};
  library.forEach((s) => tagsOf(s).forEach((t) => { count[t] = (count[t] || 0) + 1; }));
  const groups = {};
  shown.forEach((s) => { const t = SKC.tag || tagsOf(s)[0]; (groups[t] = groups[t] || []).push(s); });
  const line = (s) => `<div class="line"><span class="on">${esc(s.name)}</span><span style="flex:3 1 0">${esc(s.description)}</span>
      <span class="tg">${s.tags.map((t) => '#' + esc(t)).join(' ')}</span>
      ${s.agents && s.agents.length ? `<span class="cond" title="The agents that have it among their skills">used by ${esc(s.agents.join(', '))}</span>` : ''}
      <span class="cond fix">${wid === 'zero' ? '' : SCOPE[s.scope]}</span><button class="fix" data-tags="${esc(s.id)}" data-scope="${s.scope}" data-cur="${esc(s.tags.join(', '))}">Tags</button>
      <button class="fix" data-unshelve="${esc(s.id)}" data-scope="${s.scope}" aria-label="Remove ${esc(s.name)} from the library">Remove</button></div>`;
  mine.innerHTML = `<input class="field" id="catq" placeholder="Search the library" aria-label="Search the library" value="${esc(SKC.q)}" style="margin-top:10px;width:100%">
    <div class="tags">${['', ...Object.keys(count).sort((a, b) => count[b] - count[a] || a.localeCompare(b))].map((t) =>
      `<button class="tag ${SKC.tag === t ? 'on' : ''}" data-tag="${esc(t)}">${t ? esc(t) + ' ' + count[t] : 'All ' + library.length}</button>`).join('')}</div>
    ${Object.keys(groups).sort((a, b) => (a === UNTAGGED) - (b === UNTAGGED) || a.localeCompare(b)).map((t) => `<h3>${esc(t)}</h3>${groups[t].map(line).join('')}`).join('')
      || '<div class="note">No skill here matches.</div>'}
    <form class="inline" id="shelve" style="padding-top:12px"><input class="field" id="shelfurl" placeholder="Address of a SKILL.md, a GitHub folder or a zip" aria-label="Address of a skill" style="flex-grow:3">${scopeSelect('shelfscope', 'global')}<button class="pill">Add</button>${filePick('shelffile', 'Upload', '.md,.zip')}</form>
    <div class="note">Skills every agent here can read when the work calls for one. A specialist takes the ones it uses among its skills, and improves them here as you give it feedback: one copy, shared by all. Tags group them: a skill brings its own, you add yours. Find skills to install in the Find tab.</div>`;
  const q = $('#catq');
  q.oninput = () => { SKC.q = q.value; const at = q.selectionStart; skillsCatalog(library); const n = $('#catq'); n.focus(); n.setSelectionRange(at, at); };
  mine.querySelectorAll('[data-tag]').forEach((b) => { b.onclick = () => { SKC.tag = b.dataset.tag; skillsCatalog(library); }; });
  $('#shelve').onsubmit = (e) => { e.preventDefault(); guard(async () => { await api(`/ws/${wid}/skills`, 'POST', { url: $('#shelfurl').value, scope: scopeOf('shelfscope') }); await again(); }); };
  onFile('shelffile', async (f) => { await sendFile(`/ws/${wid}/skills/upload`, f, `&scope=${scopeOf('shelfscope')}`); await again(); });
  mine.querySelectorAll('[data-tags]').forEach((b) => {
    b.onclick = () => guard(async () => {
      const t = prompt(`Tags of ${b.dataset.tags}, separated by commas`, b.dataset.cur);
      if (t === null) return;
      await api(`/ws/${wid}/skills/${b.dataset.tags}/tags?scope=${b.dataset.scope}`, 'POST', { tags: t.split(',') }); await again();
    });
  });
  mine.querySelectorAll('[data-unshelve]').forEach((b) => {
    b.onclick = () => guard(async () => {
      if (!confirm(`Remove ${b.dataset.unshelve} from the library? Agents that use it lose it too.`)) return;
      await api(`/ws/${wid}/skills/${b.dataset.unshelve}?scope=${b.dataset.scope}`, 'DELETE'); await again();
    });
  });
}

/* The Find tab: the repos searched, a search box, and each skill found with Install. */
async function catFind(wid, again) {
  const mine = $('#cattab');
  mine.innerHTML = '<div class="note">Loading the repos…</div>';
  SKC.repos = await api(`/ws/${wid}/skills/repos`);
  const draw = (res) => {
    if (SKC.tab !== 'find' || !$('#cattab')) return;
    mine.innerHTML = `<form class="inline" id="findform" style="padding-top:10px"><input class="field" id="findq" placeholder="Search skills: contract, pdf, review…" aria-label="Search skills to install" value="${esc(SKC.fq || '')}" style="flex-grow:3">
        <select class="field" id="findrepo" aria-label="Repo" style="flex:0 1 260px"><option value="">All repos</option>${SKC.repos.map((r) => `<option ${r.repo === SKC.repo ? 'selected' : ''}>${esc(r.repo)}</option>`).join('')}</select>
        <button class="pill">Search</button></form>
      <div class="tags">${(res ? [...new Set(res.skills.flatMap((s) => s.tags))].sort() : []).map((t) => `<button class="tag ${SKC.ftag === t ? 'on' : ''}" data-ftag="${esc(t)}">${esc(t)}</button>`).join('')}</div>
      ${res ? (res.skills.map((s) => `<div class="line"><span class="on">${esc(s.name)}</span><span style="flex:3 1 0">${esc(s.description)}<br><span class="mu" style="font-size:12px">${esc(s.repo)}/${esc(s.path)}</span></span>
          <span class="tg">${s.tags.map((t) => '#' + esc(t)).join(' ')}</span>${scopeSelect('s' + btoa(s.path).replace(/\W/g, ''), 'global')}
          ${s.installed ? '<span class="cond">Installed</span>' : `<button class="fix" data-install="${esc(s.url)}" data-tags="${esc(s.tags.join(','))}" data-sel="s${btoa(s.path).replace(/\W/g, '')}">Install</button>`}</div>`).join('')
        || '<div class="note">No skill found.</div>') + (res.total > res.skills.length ? `<div class="note">${res.total - res.skills.length} more: narrow the search.</div>` : '') + res.errors.map((e) => `<div class="note">${esc(e)}</div>`).join('')
        : '<div class="note">Reading the repos…</div>'}
      <h3>Repos searched</h3>${SKC.repos.map((r) => `<div class="line"><span class="on"><a href="https://github.com/${esc(r.repo)}" target="_blank" rel="noopener">${esc(r.repo)}</a></span><span class="mu" style="flex:3 1 0">${r.own ? 'added by you' : 'built in'}</span>${r.own ? `<button class="fix" data-unrepo="${esc(r.repo)}">Remove</button>` : ''}</div>`).join('')}
      <form class="inline" id="addrepo" style="padding-top:12px"><input class="field" id="repourl" placeholder="A GitHub repo with skills: owner/name" aria-label="Add a repo" style="flex-grow:3"><button class="pill">Add repo</button></form>
      <div class="note">Swim lists each repo's folders that hold a SKILL.md. Install copies the skill's folder into your library, where it is kept in step with its repo.</div>`;
    $('#findform').onsubmit = (e) => { e.preventDefault(); SKC.fq = $('#findq').value; SKC.repo = $('#findrepo').value; search(); };
    mine.querySelectorAll('[data-ftag]').forEach((b) => { b.onclick = () => { SKC.ftag = SKC.ftag === b.dataset.ftag ? '' : b.dataset.ftag; search(); }; });
    mine.querySelectorAll('[data-install]').forEach((b) => {
      b.onclick = () => guard(async () => {
        const sel = $('#' + b.dataset.sel);
        await api(`/ws/${wid}/skills`, 'POST', { url: b.dataset.install, scope: sel ? sel.value : 'global', tags: b.dataset.tags.split(',').filter(Boolean) });
        await again();
      });
    });
    mine.querySelectorAll('[data-unrepo]').forEach((b) => { b.onclick = () => guard(async () => { await api(`/ws/${wid}/skills/repos?repo=${encodeURIComponent(b.dataset.unrepo)}`, 'DELETE'); SKC.repo = ''; catFind(wid, again); }); });
    $('#addrepo').onsubmit = (e) => { e.preventDefault(); guard(async () => { await api(`/ws/${wid}/skills/repos`, 'POST', { repo: $('#repourl').value }); catFind(wid, again); }); };
  };
  const search = () => {
    draw(null);
    guard(async () => {
      const qs = new URLSearchParams({ q: SKC.fq || '', repo: SKC.repo || '', tag: SKC.ftag || '' });
      SKC.found = await api(`/ws/${wid}/skills/find?${qs}`);
      draw(SKC.found);
    });
  };
  search();
}
