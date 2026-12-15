'use strict';
/* The browser's home (desktop window only): what the projector's browser offers in place of the page while the address
   bar is being typed in, and on a new tab (an empty page). Two lists:
   - the workspace's servers (swim/urls.py): the addresses they answer on, or did, each with Play when it needs its
     launch button started first; once started, the page opens when it answers;
   - the pages visited in this workspace's browser, kept in this browser (localStorage), each with a × to forget it.
   Above them (typing "files" finds it too), the workspace's files: its folder (the thread's copy in a thread) opened in the
   projector's explorer (files.js).
   Typing filters both; the arrows pick one, Enter opens it (or what was typed). The pane is a view drawn above the page,
   so it is put away while the home shows (`#projector.home` is one of projector.js's COVERS).
   This file loads before core.js: nothing at load time uses its helpers. */
const BH = { on: false, servers: [], q: '', pick: -1, rows: [], starting: {}, timer: 0, asked: 0 };
const HIST_MAX = 200;
const histKey = () => 'bhist:' + (S.route.wid || 'zero');
const history_ = () => { try { return JSON.parse(localStorage.getItem(histKey())) || []; } catch { return []; } };
const keepHistory = (list) => localStorage.setItem(histKey(), JSON.stringify(list.slice(0, HIST_MAX)));
/* A page the browser showed: remembered, the newest first, with how often it was visited. */
function visited(url, title) {
  if (!url || !/^https?:/i.test(url)) return;
  const list = history_(), old = list.find((h) => h.url === url);
  const again = old && Date.now() - old.at < 10000;   /* the same load says so several times (loaded, titled) */
  keepHistory([{ url, title: title || (old && old.title) || '', n: (old ? old.n || 0 : 0) + (again ? 0 : 1), at: Date.now() },
    ...list.filter((h) => h.url !== url)]);
}
function forget(url) { keepHistory(history_().filter((h) => h.url !== url)); homeDraw(); }

/* empty once the pane said so: before its first word, the page it was on is loading */
const blankPage = () => 'url' in B.state && (!B.state.url || B.state.url === 'about:blank');
/* The home shows while the address bar has the focus, or the page is empty. */
function homeWanted() { return !!DESK && B.open && !B.cur && (document.activeElement === $('#browserurl') || blankPage()); }
function homeSync() {
  const want = homeWanted();
  if (want === BH.on) return want && homeDraw();
  BH.on = want;
  $('#projector').classList.toggle('home', want);
  clearInterval(BH.timer);
  if (want) {
    DESK.browser.hide();
    homeDraw(); homeServers();
    BH.timer = setInterval(homeServers, 3000);   /* a server started or stopped meanwhile */
  } else if (B.open && !B.cur) browserShow('');
}
async function homeServers() {
  const wid = S.route.wid;
  if (!wid || !BH.on) return;
  const asked = ++BH.asked;
  try {
    const list = await api(`/ws/${wid}/urls`);
    if (asked !== BH.asked || wid !== S.route.wid) return;
    BH.servers = list;
  } catch { BH.servers = []; }
  for (const [url, s] of Object.entries(BH.starting)) {   /* started from here: open it once it answers */
    const x = BH.servers.find((y) => y.url === url);
    if (x && x.up) { delete BH.starting[url]; if (s.open) homeGo(url); }
    else if (Date.now() - s.at > 90000) delete BH.starting[url];
  }
  homeDraw();
}

/* The rows on screen, servers first; typing filters them by address and title. */
function homeRows() {
  const q = BH.q.trim().toLowerCase(), has = (...xs) => !q || xs.some((x) => String(x || '').toLowerCase().includes(q));
  const servers = BH.servers.filter((s) => has(s.url, s.label)).map((s) => ({ kind: 'server', ...s }));
  const known = new Set(servers.map((s) => s.url));
  const hist = history_().filter((h) => !known.has(h.url) && has(h.url, h.title))
    .sort((a, b) => (q ? (b.n || 0) - (a.n || 0) : 0) || b.at - a.at).slice(0, q ? 8 : 12).map((h) => ({ kind: 'page', ...h }));
  const files = has('Browse files', 'folder', 'explorer') ? [{ kind: 'files', url: '' }] : [];
  return [...files, ...servers, ...hist];
}
const play = '<svg aria-hidden="true" width="12" height="12" viewBox="0 0 12 12"><path d="M3 1.8v8.4L10 6z" fill="currentColor"/></svg>';
function homeRow(r, i) {
  const on = i === BH.pick ? ' on' : '';
  const host = r.url.replace(/^https?:\/\//, '').replace(/\/$/, '');
  if (r.kind === 'files') {
    const where = shownThread() ? "this thread's copy of the folder" : 'the workspace folder';
    return `<li class="bhrow${on}" data-files="1" data-i="${i}"><span class="bhfav">${PIC.folder}</span><span class="bhname">Browse files</span><span class="bhsub mu">${esc(where)}</span></li>`;
  }
  if (r.kind === 'server') {
    const starting = !!BH.starting[r.url];
    const state = r.up ? '<span class="bhdot up" title="Answering"></span>' : `<span class="bhdot" title="${starting ? 'Starting' : 'Not running'}"></span>`;
    const act = r.up ? '' : starting ? '<span class="bhstate mu">Starting…</span>'
      : r.launch ? `<button type="button" class="bhplay" data-play="${esc(r.url)}" title="Start ${esc(r.label)}, then open it">${play}<span>Start</span></button>`
      : '<span class="bhstate mu">Not running</span>';
    return `<li class="bhrow${on}${r.up ? '' : ' down'}" data-url="${esc(r.url)}" data-i="${i}">${state}<span class="bhname">${esc(host)}</span><span class="bhsub mu">${esc(r.label)}</span>${act}</li>`;
  }
  return `<li class="bhrow${on}" data-url="${esc(r.url)}" data-i="${i}"><span class="bhfav">${PIC.address}</span><span class="bhname">${esc(r.title || host)}</span><span class="bhsub mu">${esc(r.title ? host : '')}</span>`
    + `<button type="button" class="bhx" data-forget="${esc(r.url)}" aria-label="Forget ${esc(r.url)}" title="Remove from suggestions">×</button></li>`;
}
function homeDraw() {
  if (!BH.on) return;
  const rows = BH.rows = homeRows();
  if (BH.pick >= rows.length) BH.pick = rows.length - 1;
  const servers = rows.map((r, i) => [r, i]).filter(([r]) => r.kind === 'server'), pages = rows.map((r, i) => [r, i]).filter(([r]) => r.kind === 'page');
  const typed = BH.q.trim(), files = rows.map((r, i) => [r, i]).filter(([r]) => r.kind === 'files');
  $('#browserhome').innerHTML = `<div class="bhcol">
    ${files.length ? `<h3>Files</h3><ul>${files.map(([r, i]) => homeRow(r, i)).join('')}</ul>` : ''}
    ${servers.length ? `<h3>Servers in this workspace</h3><ul>${servers.map(([r, i]) => homeRow(r, i)).join('')}</ul>` : typed ? '' : '<h3>Servers in this workspace</h3><p class="mu bhnone">None yet. An address a launch button\'s server prints when it starts shows here.</p>'}
    ${pages.length ? `<h3>${typed ? 'Visited' : 'Recent'}</h3><ul>${pages.map(([r, i]) => homeRow(r, i)).join('')}</ul>` : ''}
    ${typed && !rows.length ? `<p class="mu bhnone">Enter opens ${esc(typed)}</p>` : ''}
  </div>`;
}
/* The workspace's folder (the thread's copy in a thread) in the projector's explorer, a tab named after the workspace. */
async function homeFiles() {
  const wid = S.route.wid || 'zero', tid = shownThread() ? shownThread().id : '';
  try {
    const f = (await api(`/ws/${wid}/files/which`, 'POST', { thread: tid, paths: ['.'] }))['.'];
    if (!f) return alert('This workspace has no folder to browse.');
    openFile(f, ws() ? ws().name : '');
    $('#browserurl').blur();
  } catch (err) { alert(`The files could not open: ${err.message}`); }
}
function homeGo(url) {
  $('#browserurl').value = url;
  browserGo(url);   /* in this workspace's pane, a server of this machine through the dev proxy (projector.js) */
}
async function homeStart(url) {
  const r = BH.servers.find((s) => s.url === url), cut = r && (ws().shortcuts || []).find((s) => s.command === r.launch);
  if (!cut) return;
  BH.starting[url] = { at: Date.now(), open: true };
  homeDraw();
  const t = shownThread(), thread = t ? t.id : null, wid = S.route.wid;
  try {
    if (cut.steps) await api(`/ws/${wid}/launch`, 'POST', { command: cut.command, thread });
    else await api(`/ws/${wid}/terminals`, 'POST', { command: cut.command, name: cut.name, folder: !!cut.folder, thread });
    if (typeof load === 'function') load().catch(() => {});   /* the dock shows its terminal */
  } catch (err) { delete BH.starting[url]; alert(`${cut.name} could not start: ${err.message}`); }
  homeServers();
}

function initBrowserHome() {
  if (!DESK) return;
  const bar = $('#browserurl'), box = $('#browserhome');
  bar.addEventListener('focus', () => { BH.q = ''; BH.pick = -1; homeSync(); });
  bar.addEventListener('blur', () => setTimeout(homeSync, 0));
  bar.addEventListener('input', () => { BH.q = bar.value; BH.pick = BH.q.trim() ? 0 : -1; homeDraw(); });
  bar.addEventListener('keydown', (e) => {
    if (!BH.on) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const n = BH.rows.length;
      if (!n) return;
      BH.pick = e.key === 'ArrowDown' ? (BH.pick + 1) % n : (BH.pick <= 0 ? n - 1 : BH.pick - 1);
      homeDraw();
    } else if (e.key === 'Enter' && BH.pick >= 0 && BH.rows[BH.pick]) {
      e.preventDefault();
      const r = BH.rows[BH.pick];
      if (r.kind === 'files') return homeFiles();
      if (r.kind === 'server' && !r.up && r.launch) return homeStart(r.url);
      homeGo(r.url);
    } else if (e.key === 'Escape') { e.preventDefault(); bar.value = blankPage() ? '' : B.state.url || ''; bar.blur(); }
    else if (e.key === 'Delete' && e.shiftKey && BH.rows[BH.pick] && BH.rows[BH.pick].kind === 'page') { e.preventDefault(); forget(BH.rows[BH.pick].url); }
  });
  box.addEventListener('mousedown', (e) => { if (!e.target.closest('input, textarea')) e.preventDefault(); });   /* the address bar keeps the focus */
  box.addEventListener('click', (e) => {
    const x = e.target.closest('[data-forget]');
    if (x) return forget(x.dataset.forget);
    const p = e.target.closest('[data-play]');
    if (p) return homeStart(p.dataset.play);
    if (e.target.closest('[data-files]')) return homeFiles();
    const row = e.target.closest('[data-url]');
    if (!row) return;
    const r = BH.rows[+row.dataset.i];
    if (r && r.kind === 'server' && !r.up && r.launch) return homeStart(r.url);
    homeGo(row.dataset.url);
  });
  box.addEventListener('mousemove', (e) => { const row = e.target.closest('[data-i]'); if (row && +row.dataset.i !== BH.pick) { BH.pick = +row.dataset.i; box.querySelectorAll('.bhrow').forEach((li) => li.classList.toggle('on', +li.dataset.i === BH.pick)); } });
  DESK.browser.onState((s) => { if (!s.loading && s.url) visited(s.url, s.title); setTimeout(homeSync, 0); });
}
