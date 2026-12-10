'use strict';

/* ---------------------------------------------------------------- across: Zero delegates, one thread, two views
   Zero's agent hands a project's work to that project's own agent: it starts a thread there (`origin` on it,
   `started` on Zero's). That thread is kept once, in its project, and read from two places:
   - in its project, it reads as Zero and the project's agent: the brief and what the owner sent from Zero are signed Zero;
   - from Zero (`#/w/zero/t/<project>/<thread>`, `seat` on the route), it reads as the owner and that agent: the owner
     reads the replies as written and answers them, and what they send is marked `via: zero` (acrossVia).
   In Zero's own conversation, each thread it started is a card under the reply that started it, with how it goes.
   The helpers that need no page are tested in tests/desktop/across.test.js. */
const ACROSS_ZERO = "Zero's agent";   /* who signs what Zero's agent wrote in a project (agent.FROM_ZERO) */

/* Whether the thread on screen is read from Zero. The phone, which is Zero's from end to end, says so for every thread Zero started (mobile.js). */
function acrossSeat(t) { return !!(t && t.origin) && S.route.seat === 'zero'; }
/* Where a thread Zero started opens from Zero. */
function acrossHash(x) { return `#/w/zero/t/${encodeURIComponent(x.workspace)}/${encodeURIComponent(x.id)}`; }
/* What Zero's agent is called. */
const zeroName = () => agentName((S.workspaces || []).find((w) => w.id === 'zero')) || 'Zero';

/* Who a message of the owner's side is signed by, for the view it is read in: `seat` from Zero, else in its project. */
function acrossWho(t, m, seat, zero) {
  if (!t.origin) return m.who;
  const brief = m.who === ACROSS_ZERO;
  if (seat) return brief ? `You, written by ${zero}` : m.who;
  return brief || m.via === 'zero' ? zero : m.who;
}
/* The body of a message the owner sends to the thread on screen: marked as sent through Zero when it is read from there. */
function acrossVia(path, method, body, seat) {
  return seat && method === 'POST' && body && /\/threads\/[^/]+\/messages$/.test(path) ? { ...body, via: 'zero' } : body;
}
/* How a thread Zero started is going, in a few words. */
function acrossState(x) {
  if (x.approval) return ['asking', `Wants to use ${x.approval}`];
  if (x.running) return ['working', x.activity || 'Working'];
  if (x.needs_you) return ['waiting', (typeof WHY === 'object' && WHY[x.why]) || 'Needs you'];
  if (x.archived) return ['', 'Archived'];
  if (x.unmerged) return ['idle', 'Work waiting to be merged'];
  if (x.suggest_archive) return ['done', 'Looks finished'];
  return [x.agent ? 'done' : '', x.agent ? 'Replied' : 'Not started yet'];
}
/* Under which message each started thread's card goes: the first reply written after the thread was made (the turn
   that started it), or the end while that turn still runs. Gives { index of the message, or -1: [threads] }. */
function acrossPlace(messages, started) {
  const at = {};
  for (const x of started || []) {
    let i = messages.findIndex((m) => m.role !== 'user' && m.time >= x.created);
    if (i < 0) i = -1;
    (at[i] = at[i] || []).push(x);
  }
  return at;
}
function acrossCard(x) {
  const [icon, words] = acrossState(x), hot = x.approval || (x.needs_you && !x.running);
  const said = x.agent && x.preview ? x.preview.replace(/[`*#]/g, '') : '';
  return `<a class="across ${hot ? 'hot' : ''} ${x.unread ? 'unread' : ''} ${x.archived ? 'gone' : ''}" href="${acrossHash(x)}" style="--tag:${accent(x.colour)}" title="Open this thread: read ${esc(x.who)}'s replies and answer them">
    <span class="top"><span class="tag">${esc(x.num + ' ' + x.name)}</span><span class="title">${esc(x.title)}</span><span class="time cond">${when(x.updated)}</span></span>
    <span class="state">${icon ? Life.icon(icon, { size: 10 }) : ''}<b>${esc(x.who)}</b><span>${esc(words)}</span>${x.tasks_total ? `<span class="mu">${x.tasks_done} of ${x.tasks_total}</span>` : ''}</span>
    ${said ? `<span class="said">${esc(said)}</span>` : ''}</a>`;
}
const acrossCards = (list) => (list && list.length ? `<div class="acrosses">${list.map(acrossCard).join('')}</div>` : '');
/* The line under a thread's title that says who is in it, for a thread Zero started; '' for any other. */
function acrossWith(t, agentLink) {
  if (!t.origin) return '';
  const w = ws();
  if (acrossSeat(t)) return `You and ${agentLink}, in <a href="#/w/${esc(w.id)}/t/${esc(t.id)}" title="This thread is kept in ${esc(w.name)}, with its work and its history. Open it there" style="color:${accent(w.colour)}">${esc(w.num + ' ' + w.name)}</a>. ${esc(zeroName())} wrote the brief.`;
  return `${esc(zeroName())} and ${agentLink}, for you. <a href="${acrossHash({ workspace: w.id, id: t.id })}" title="Read and answer it from Zero">Open from Zero</a>`;
}
if (typeof module !== 'undefined') module.exports = { acrossWho, acrossVia, acrossPlace, acrossState, ACROSS_ZERO };
