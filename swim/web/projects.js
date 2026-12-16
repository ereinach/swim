/* Projects: a workspace that lives in another (`under` in its workspace.json, store.is_project). The same folder, threads,
   knowledge and agent as a workspace, but no perimeter of its own: no place on the rail, no inbox, no settings. Its
   workspace's home lists them; a project graduates, and a workspace becomes a project of another, from its Danger zone. */
const projectsOf = (wid) => S.workspaces.filter((x) => x.under === wid);
const projectHome = (w) => S.workspaces.find((x) => x.id === w.under) || {};
// The workspaces in rail order, each followed by its projects (a project whose workspace is gone stands alone).
const wsNested = () => S.workspaces.filter((w) => !w.under || !projectHome(w).id).flatMap((w) => [w, ...projectsOf(w.id)]);
/* The rail's entry of a workspace also counts what its projects hold: one that works or waits on the owner shows on its number. */
function railEntry(x) {
  const mine = projectsOf(x.id);
  if (!mine.length) return x;
  const sum = (k) => mine.reduce((n, p) => n + (p[k] || 0), x[k] || 0);
  return { ...x, unread: sum('unread'), working: sum('working'), asking: sum('asking') };
}
/* In the bar of a project: the workspace it lives in, a click away. */
const projectCrumb = (w) => { const h = projectHome(w); return `<button class="crumb" data-go="#/w/${esc(w.under)}" title="A project of ${esc(h.name || '')}"><span class="num">${esc(h.num || '')}</span> ${esc(h.name || '')}</button><span class="mu">/</span>`; };
/* The line at the top of a project's Preferences: whose settings it runs with. */
function projectNote(w) {
  const h = projectHome(w), at = w.under === 'zero' ? 'Settings' : `${h.name}'s Preferences`;
  return `${esc(w.name)} is a project of ${esc(h.name || '')}: its agents, access, tools and model are that workspace's, set in <a href="#/w/${esc(w.under)}/admin">${esc(at)}</a>.`;
}
function projectRow(p) {
  const state = p.asking ? `${Life.icon('asking', { size: 9 })}<span>waiting for permission</span>` : p.working ? `${Life.icon('working', { size: 9 })}<span>working</span>` : p.unread ? `<span>${p.unread} unread</span>` : '';
  return `<button class="prow ${p.unread || p.asking ? 'unread' : ''}" data-go="#/w/${esc(p.id)}" style="--wc:${accent(p.colour)}">
    <span class="nm">${esc(p.name)}</span><span class="st mu">${state}</span>
    <span class="mu cond">${p.open ? `${p.open} open thread${p.open > 1 ? 's' : ''}` : 'no open thread'}</span><span class="time cond">${p.latest ? when(p.latest) : ''}</span></button>`;
}
function projectsDraw() {
  const el = $('#projects'), list = projectsOf(S.route.wid);
  if (!el) return;
  const html = list.length ? `<div class="phead mu cond">Projects</div>${list.map(projectRow).join('')}` : '';
  if (el.dataset.html !== html) { el.innerHTML = html; el.dataset.html = html; }
}
/* The Danger zone's section: move a workspace into another as a project, or graduate a project. Nothing moves on disk. */
function projectSection(w) {
  if (w.under) {
    return `<section class="stack"><h2>Project</h2>
      <div class="inline"><button class="pill" id="graduate">Graduate to a workspace</button><span class="note">${esc(w.name)} is a project of ${esc(projectHome(w).name || '')}. Graduated, it gets its own number on the rail, its own settings again, and may have accounts and an inbox of its own. Its folder, threads and knowledge stay as they are.</span></div></section>`;
  }
  const homes = S.workspaces.filter((x) => !x.under && x.id !== w.id), has = projectsOf(w.id).length;
  return `<section class="stack"><h2>Project</h2>
      <div class="inline"><select class="field" id="demotein" aria-label="The workspace it becomes a project of" ${has ? 'disabled' : ''}>${homes.map((x) => `<option value="${esc(x.id)}">${esc(x.num + ' ' + x.name)}</option>`).join('')}</select><button id="demote" ${has ? 'disabled' : ''}>Make it a project there</button><span class="note">${has ? 'This workspace has projects of its own: graduate or move them first.' : 'For work that needs no mail or accounts of its own. It leaves the rail, is listed on that workspace\'s home, and runs with that workspace\'s access and settings. Its folder, threads, knowledge and agent stay as they are, and it graduates back in a click.'}</span></div></section>`;
}
function projectBind(w, c) {
  const set = (under) => guard(async () => { await c.save({ under }); });
  if ($('#graduate')) $('#graduate').onclick = () => set('');
  if ($('#demote')) $('#demote').onclick = () => set($('#demotein').value);
}
