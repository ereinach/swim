/* The dashboard, a tab beside Home, Archived and History: how much time went into each workspace over a period, the
   owner's screen time or the agents' working time, and what each one holds. Zero's shows every workspace, another
   workspace's only itself. A workspace opens on it the first time it is visited in a day (`stale`). Drawn as a
   Game of Life board: every workspace is a row of cells, one cell per hour, quarter day, day or week of the period, alive as much as it was worked in,
   in the workspace's colour. The screen time is counted here too: once a minute, while the owner is on Swim.
   dashboard.py does the counting. Loaded before core.js, whose helpers ($, esc, api, go, accent) it uses. */
'use strict';

const DB = { range: localStorage.getItem('dashrange') || 'today', who: localStorage.getItem('dashwho') || 'you', wid: '', got: null, at: 0, html: '' };
const WHO = { you: ['You', 'Your screen time on Swim'], agents: ['Agents', "The agents' working time"] };
const COUNTS = [['threads', 'Threads', 'Active threads'], ['tasks', 'Backlog', 'Open items of the backlog'],
  ['people', 'People', 'People linked'], ['knowledge', 'Knowledge', 'Files in the knowledge base'], ['agents', 'Specialists', 'Specialist agents']];
const REFRESH = 30000;   /* the counting reads every thread of every workspace: not on every tick */

function spent(sec, short) {
  const m = Math.round(sec / 60);
  if (!m) return sec ? '<1 min' : short ? '' : '0 min';
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ' ' + String(m % 60).padStart(2, '0') : ''}`;
}
/* When a cell starts and ends, said for its tooltip. */
function cellSpan(start, size, i) {
  const a = new Date(start.getTime() + i * size * 1000), b = new Date(a.getTime() + size * 1000);
  const day = (d) => d.toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' });
  const hm = (d) => d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
  if (size < 86400) return `${day(a)}, ${hm(a)} to ${hm(b)}`;
  if (size === 86400) return day(a);
  return `${day(a)} to ${day(new Date(b.getTime() - 1))}`;
}
/* How alive a cell is: four steps, from the busiest cell on the board. A cell nobody worked in is dead. */
const level = (s, top) => (!s ? 0 : Math.min(4, Math.ceil((4 * s) / top)));

/* The time shown on the board: the owner's (`screen`) or the agents'. */
const secs = (x) => (DB.who === 'you' ? x.screen_seconds : x.seconds);
const row = (w) => (DB.who === 'you' ? w.screen : w.cells);

const scope = () => (DB.wid === 'zero' ? 'every workspace' : 'this workspace');
function dashHero(d) {
  const m = Math.round(secs(d) / 60), h = Math.floor(m / 60), label = d.ranges.find((r) => r.key === d.range).label;
  return `<div class="hero" title="${WHO[DB.who][1]}, ${scope()}, ${esc(label.toLowerCase())}">
    ${h ? `${Life.digits(h, { cell: 8 })}<span class="unit">h</span>` : ''}${Life.digits(h ? String(m % 60).padStart(2, '0') : m, { cell: 8 })}<span class="unit">min</span></div>`;
}
function dashRows(d) {
  const start = new Date(d.start), top = Math.max(1, ...d.workspaces.flatMap(row));
  const head = `<div class="dr dh"><span></span><span></span><span class="tm" title="${WHO.you[1]}">You</span><span class="tm" title="${WHO.agents[1]}">Agents</span>${COUNTS.map(([, l, t]) => `<span class="ct" title="${t}">${l}</span>`).join('')}</div>`;
  const rows = d.workspaces.map((w) => `
    <button class="dr" data-go="#/w/${esc(w.id)}" style="--wc:${accent(w.colour)}" aria-label="${esc(`${w.num} ${w.name}: you ${spent(w.screen_seconds)}, agents ${spent(w.seconds)}`)}">
      <span class="wn"><span class="num">${esc(w.num)}</span><span class="nm">${esc(w.name)}</span></span>
      <span class="cells" style="--n:${row(w).length}">${row(w).map((s, i) => `<i class="l${level(s, top)}" title="${esc(`${cellSpan(start, d.cell, i)}: ${spent(s)}`)}"></i>`).join('')}</span>
      <span class="tm num${DB.who === 'you' ? '' : ' off'}">${spent(w.screen_seconds, true)}</span><span class="tm num${DB.who === 'agents' ? '' : ' off'}">${spent(w.seconds, true)}</span>
      ${COUNTS.map(([k]) => `<span class="ct num${w.counts[k] ? '' : ' zero'}">${w.counts[k]}</span>`).join('')}
    </button>`).join('');
  return head + rows;
}
function dashTiles(d) {
  return `<div class="tiles">${COUNTS.map(([k, l, t]) => `<div class="tile" title="${t}, ${scope()}">${Life.digits(d.total[k], { cell: 5 })}<span>${l}</span></div>`).join('')}</div>`;
}
function dashHtml(d) {
  return `<div class="dash">
    <div class="dtop">${dashHero(d)}
      <div class="inline"><div class="seg" role="group" aria-label="Whose time">${Object.entries(WHO).map(([k, [l, t]]) => `<button class="${DB.who === k ? 'on' : ''}" data-who="${k}" aria-pressed="${DB.who === k}" title="${t}">${l}</button>`).join('')}</div>
      <select class="field" id="dashrange" aria-label="Period">${d.ranges.map((r) => `<option value="${r.key}" ${r.key === d.range ? 'selected' : ''}>${esc(r.label)}</option>`).join('')}</select></div></div>
    ${dashTiles(d)}
    <div class="board">${dashRows(d)}</div></div>`;
}
/* Draws the workspace's dashboard into #dash. `fresh` fetches again; otherwise only once the last count is old. */
async function dashboard(fresh) {
  const wid = S.route.wid;
  if (!fresh && DB.got && DB.wid === wid && Date.now() - DB.at < REFRESH) return;
  const range = DB.range, d = await api(`/ws/${encodeURIComponent(wid)}/dashboard?range=${encodeURIComponent(range)}`);
  if (range !== DB.range || wid !== S.route.wid) return;
  DB.wid = wid;
  DB.got = d; DB.at = Date.now();
  const el = $('#dash');
  if (!el) return;
  const html = dashHtml(d);
  if (html === DB.html && el.firstChild) return;
  el.innerHTML = html; DB.html = html;
  document.querySelectorAll('#dash [data-who]').forEach((b) => { b.onclick = () => { DB.who = b.dataset.who; localStorage.setItem('dashwho', DB.who); DB.html = ''; dashboard(true); }; });
  $('#dashrange').onchange = (e) => { DB.range = e.target.value; localStorage.setItem('dashrange', DB.range); dashboard(true); };
}

/* Screen time: once a minute, the workspace on screen, while the owner is there: the window has the focus and was
   used in the last two minutes, and the screensaver is not up. Settings belongs to no workspace and is not counted. */
let dashInput = Date.now();
for (const e of ['pointermove', 'pointerdown', 'keydown', 'wheel', 'scroll']) addEventListener(e, () => { dashInput = Date.now(); }, { passive: true, capture: true });
setInterval(() => {
  if (document.hidden || !document.hasFocus() || Date.now() - dashInput > 120000 || Soup.on() || !S.route.wid || S.route.page === 'admin') return;
  const wid = S.route.wid;
  stamp(wid);
  api(`/ws/${encodeURIComponent(wid)}/screen`, 'POST').then((r) => guardianShow(wid, r.guardian)).catch(() => {});   /* guardian.js */
}, 60000);

/* When the owner was last on each workspace, in this browser. A workspace not visited for a day opens on its
   dashboard; otherwise on Home. */
const DAY_MS = 864e5;
function visits() { try { return JSON.parse(localStorage.getItem('visited') || '{}'); } catch { return null; } }
const stale = (wid) => { const v = visits(); return !!v && Date.now() - (v[wid] || 0) > DAY_MS; };   /* no storage: always Home */
function stamp(wid) { try { localStorage.setItem('visited', JSON.stringify({ ...visits(), [wid]: Date.now() })); } catch { /* no storage */ } }
