/* The folder browser: a window like the system's own. Places on the left, back/forward/up and an editable path above,
   a list of folders (files greyed, for context) with their dates, a filter, hidden folders, New folder in place.
   Click selects, double click or Enter opens, Backspace goes up, arrows move. folderPicker(start) answers a path, or null. */
function folderPicker(start = '') {
  return new Promise((done) => {
    const back = [], fwd = [];
    let cur = null, sel = null, hidden = false, filter = '', making = false;
    const el = document.createElement('div');
    el.className = 'fp-back';
    el.innerHTML = `<div class="fp" role="dialog" aria-modal="true" aria-label="Choose a folder">
      <div class="fp-bar"><button class="outline" id="fpback" aria-label="Back">←</button><button class="outline" id="fpfwd" aria-label="Forward">→</button><button class="outline" id="fpup" aria-label="Parent folder">↑</button>
        <input id="fppath" aria-label="Path" spellcheck="false"><input id="fpfilter" placeholder="Filter" aria-label="Filter this folder"></div>
      <div class="fp-main"><nav class="fp-places" id="fpplaces"></nav>
        <div class="fp-list"><div class="fp-head"><span>Name</span><span>Modified</span></div><div class="fp-rows" id="fprows" tabindex="0"></div></div></div>
      <div class="fp-foot"><label class="inline" style="gap:6px"><input type="checkbox" id="fphid"> Hidden folders</label><button class="outline" id="fpnew">New folder</button><span class="fp-pick note" id="fppick"></span>
        <button class="outline" id="fpcancel">Cancel</button><button class="pill" id="fpuse">Choose</button></div></div>`;
    document.body.appendChild(el);
    const q = (s) => el.querySelector(s), finish = (v) => { document.removeEventListener('keydown', onkey, true); el.remove(); done(v); };
    const when = (t) => (t ? new Date(t * 1000).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }) : '');
    const join = (a, b) => a.replace(/\/$/, '') + '/' + b;
    const visible = () => (cur ? cur.entries.filter((e) => e.name.toLowerCase().includes(filter.toLowerCase())) : []);
    const draw = () => {
      q('#fppath').value = cur.path; q('#fpup').disabled = !cur.parent; q('#fpback').disabled = !back.length; q('#fpfwd').disabled = !fwd.length;
      q('#fpplaces').innerHTML = cur.places.map((p) => `<button data-fp="${esc(p.path)}" class="${p.path === cur.path ? 'cur' : ''}">${esc(p.name)}</button>`).join('');
      const rows = visible().map((e) => `<div class="fp-row ${e.dir ? '' : 'file'} ${e.name === sel ? 'sel' : ''}" data-name="${esc(e.name)}" data-dir="${e.dir ? 1 : ''}"><span>${e.dir ? '📁' : '📄'} ${esc(e.name)}</span><span>${when(e.mtime)}</span></div>`).join('');
      q('#fprows').innerHTML = (making ? '<div class="fp-row sel"><span>📁 <input id="fpnewname" placeholder="Folder name" aria-label="Name of the new folder"><span class="note" id="fpnewerr"></span></span><span></span></div>' : '') + (rows || (making ? '' : '<div class="note" style="padding:12px">Nothing here.</div>'));
      q('#fppick').textContent = sel ? join(cur.path, sel) : cur.path;
      if (making) { const i = q('#fpnewname'); i.focus(); i.onkeydown = (e) => { e.stopPropagation(); if (e.key === 'Escape') { making = false; draw(); } if (e.key === 'Enter') create(i.value); }; }
    };
    const load = async (path, push = true) => {
      try {
        const d = await api('/folders?path=' + encodeURIComponent(path) + (hidden ? '&hidden=1' : ''));
        if (cur && push && d.path !== cur.path) { back.push(cur.path); fwd.length = 0; }
        cur = d; sel = null; making = false; filter = ''; q('#fpfilter').value = ''; draw(); q('#fprows').focus();
      } catch (e) { q('#fppath').value = cur ? cur.path : ''; q('#fppick').textContent = e.message || 'Not a folder'; }
    };
    const create = async (name) => {
      try { const r = await api('/folders', 'POST', { path: cur.path, name }); await load(r.path); }
      catch (e) { q('#fpnewerr').textContent = e.message || 'Could not make the folder'; }
    };
    const open = (name) => load(join(cur.path, name));
    const move = (by) => {
      const dirs = visible().filter((e) => e.dir); if (!dirs.length) return;
      const i = dirs.findIndex((e) => e.name === sel); sel = dirs[Math.max(0, Math.min(dirs.length - 1, (i < 0 ? (by > 0 ? -1 : dirs.length) : i) + by))].name;
      draw(); q('.fp-row.sel')?.scrollIntoView({ block: 'nearest' });
    };
    const onkey = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); return finish(null); }
      if (making || e.target.tagName === 'INPUT') return;
      if (e.key === 'ArrowDown') { e.preventDefault(); move(1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); move(-1); }
      else if (e.key === 'Enter') { e.preventDefault(); sel ? open(sel) : finish(cur.path); }
      else if (e.key === 'Backspace' && cur.parent) { e.preventDefault(); load(cur.parent); }
    };
    document.addEventListener('keydown', onkey, true);
    el.onclick = (e) => {
      if (e.target === el) return finish(null);
      const go = e.target.closest("[data-fp]"), row = e.target.closest('.fp-row[data-name]');
      if (go) load(go.dataset.fp);
      else if (row && row.dataset.dir) { sel = row.dataset.name; draw(); }
    };
    el.ondblclick = (e) => { const row = e.target.closest('.fp-row[data-dir="1"]'); if (row) open(row.dataset.name); };
    q('#fpback').onclick = () => { const p = back.pop(); if (p) { fwd.push(cur.path); load(p, false); } };
    q('#fpfwd').onclick = () => { const p = fwd.pop(); if (p) { back.push(cur.path); load(p, false); } };
    q('#fpup').onclick = () => cur.parent && load(cur.parent);
    q('#fppath').onkeydown = (e) => { if (e.key === 'Enter') load(e.target.value.trim()); e.stopPropagation(); };
    q('#fpfilter').oninput = (e) => { filter = e.target.value; sel = null; draw(); };
    q('#fpfilter').onkeydown = (e) => { e.stopPropagation(); if (e.key === 'Enter') { const d = visible().find((x) => x.dir); if (d) open(d.name); } };
    q('#fphid').onchange = (e) => { hidden = e.target.checked; load(cur.path, false); };
    q('#fpnew').onclick = () => { making = true; draw(); };
    q('#fpcancel').onclick = () => finish(null);
    q('#fpuse').onclick = () => finish(sel ? join(cur.path, sel) : cur.path);
    load(start).then(() => { if (!cur) load(''); });
  });
}
