/* The owner's goals at a glance (day.py, day.js): hovering Swim's logo in the bar shows the week's goals and today's;
   hovering the workspace's name, only those of that workspace (a week's goal by the workspace its `#` names, a day's
   goal by its own). Ctrl+T (Alt+T where Ctrl+T is the browser's) opens the take-over of the hour, with no countdown. */
'use strict';

/* A goal's text, its `#workspace` marks drawn as chips in that workspace's colour. */
function dayMarks(text) {
  return esc(String(text || '').replace(/^\s*\*/, '')).replace(/(^|\s)#([\w-]+)/g, (m, sp, slug) => {
    const w = S.workspaces.find((x) => x.id.toLowerCase() === slug.toLowerCase() || String(x.name || '').toLowerCase() === slug.toLowerCase());
    return `${sp}<span class="daymark"${w ? ` style="--mk:${accent(w.colour)}"` : ''}>${esc(w ? w.name : slug)}</span>`;
  });
}

/* The week's goals as rows: a ring, ticked once reached, the text, and today's todos under it. */
function dayWeekRows(goals, d, pick) {
  return `<ul class="dayweeks">${goals.map((k) => {
    const under = (d.goals || []).filter((g) => g.goal === k.id), n = under.filter((g) => g.done).length;
    const can = pick && !k.done;   /* the morning box: a click names it in the day's field */
    return `<li class="${k.done ? 'done' : ''}"${can ? ` data-weekpick="${esc(k.text)}" role="button" tabindex="0" title="Put a todo under this goal"` : ''}><span class="ring" aria-hidden="true">${k.done ? '✓' : ''}</span><span class="txt">${dayMarks(k.text)}</span>${under.length ? `<span class="mu small num">${n}/${under.length}</span>` : ''}</li>`;
  }).join('')}</ul>`;
}

/* The week's goals in a sheet (the morning box): a small card above the day's box. */
const dayWeekLine = (d) => (d.week?.goals.length ? `<div class="dayweekcard"><div class="mu cond">This week</div>${dayWeekRows(d.week.goals, d, true)}</div>` : '');

/* ------------------------------------------------------------ the hover card */
const PEEK = { el: null, at: null, show: 0, hide: 0, d: null, when: 0 };
async function peekData() {
  if (!PEEK.d || Date.now() - PEEK.when > 30000) { PEEK.d = await api('/day'); PEEK.when = Date.now(); }
  return PEEK.d;
}
function peekBody(d, w) {
  const mine = (x) => !w || x.workspace === w.id || (w.under && x.workspace === w.under);
  const week = (d.week?.goals || []).filter(mine), today = d.goals.filter(mine);
  const left = today.filter((g) => !g.done).length;
  const waits = (d.waiting || []).filter((g) => !g.done && mine(g));
  const todayRows = today.length ? `<ul class="daypeekday">${today.map((g) => `<li class="${g.done ? 'done' : ''}"><span class="ring" aria-hidden="true">${g.done ? '✓' : ''}</span><span class="txt">${esc(g.text)}${w ? '' : ` <span class="mu small">${esc(g.name)}</span>`}</span></li>`).join('')}</ul>`
    : `<div class="mu small">${w ? 'Nothing for this workspace today.' : 'Nothing on today\'s list yet.'}</div>`;
  return `${w ? `<div class="mu cond">Goals for ${esc(w.name)}</div>` : ''}
    <section><div class="daypeekhead"><b>This week</b></div>${week.length ? dayWeekRows(week, d) : `<div class="mu small">${w ? 'No goal of the week names this workspace.' : 'No goals for this week yet.'}</div>`}</section>
    <section><div class="daypeekhead"><b>Today</b>${today.length ? `<span class="mu small num">${left ? `${left} open` : 'all done'}</span>` : ''}</div>${todayRows}</section>
    ${waits.length ? `<section><div class="daypeekhead"><b>Waiting on</b><span class="mu small num">${waits.length}</span></div><ul class="daypeekday">${waits.map((g) => `<li><span class="ring wait" aria-hidden="true"></span><span class="txt">${esc(g.text)} <span class="mu small num">${g.days ? g.days + ' d' : 'today'}${w ? '' : ' · ' + esc(g.name)}</span></span></li>`).join('')}</ul></section>` : ''}`;
}
async function peekShow(at) {
  const w = at.matches('[data-logo]') ? null : seated();
  if (!at.matches('[data-logo]') && !w) return;
  const d = await peekData().catch(() => null);
  if (!d || !at.isConnected) return;
  if (!PEEK.el) {
    PEEK.el = document.createElement('div');
    PEEK.el.id = 'daypeek';
    PEEK.el.setAttribute('role', 'tooltip');
    document.body.append(PEEK.el);
  }
  PEEK.el.innerHTML = peekBody(d, w);
  const r = at.getBoundingClientRect();
  PEEK.el.style.left = Math.max(8, Math.min(r.left, innerWidth - PEEK.el.offsetWidth - 8)) + 'px';
  PEEK.el.style.top = r.bottom + 6 + 'px';
  PEEK.el.classList.add('show');
}
function peekHide() {
  clearTimeout(PEEK.show); PEEK.at = null;
  PEEK.el?.classList.remove('show');
}
document.addEventListener('mouseover', (e) => {
  if (e.target.closest('#daypeek')) { clearTimeout(PEEK.hide); return; }
  const at = e.target.closest('#bar [data-logo], #bar .name');
  if (at === PEEK.at) { clearTimeout(PEEK.hide); return; }
  clearTimeout(PEEK.show); clearTimeout(PEEK.hide);
  if (!at) { if (PEEK.at || PEEK.el?.classList.contains('show')) PEEK.hide = setTimeout(peekHide, 200); return; }
  PEEK.el?.classList.remove('show');
  PEEK.at = at;
  PEEK.show = setTimeout(() => peekShow(at), 250);
});
document.addEventListener('mousedown', (e) => { if (!e.target.closest('#daypeek')) peekHide(); });

/* ------------------------------------------------------------ Ctrl+T: the take-over of the hour, asked */
window.addEventListener('keydown', (e) => {
  const mods = MAC ? e.ctrlKey && !e.metaKey && !e.altKey : e.altKey && !e.ctrlKey && !e.metaKey;
  if (!mods || e.shiftKey || e.code !== 'KeyT' || e.isComposing || inTerm()) return;
  e.preventDefault();
  if (!e.repeat && S.route.page !== 'day') { peekHide(); dayHour('', 0); }
});
