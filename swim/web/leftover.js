'use strict';
/* Left running (swim/leftover.py): what threads' agents started and left behind once their turn ended, in Preferences →
   Agents. Each with the thread it came from, its memory and age, and Stop: it and all it started end. Nothing is
   stopped by itself; in Zero (Settings), every workspace's. */
function leftoverSection() {
  return `<section class="stack" id="leftover"><h2>Left running</h2><div id="leftrows"><div class="mu">Looking…</div></div>
    <div class="note">What agents started (an experiment, a dev server, a watcher) and left running after their turn ended. Each holds memory until it ends. Stop ends it and everything it started; the agent is also told at its next turn what it left running.</div></section>`;
}
async function leftoverDraw() {
  const box = $('#leftrows');
  if (!box) return;
  const wid = S.route.wid, { left } = await api(`/ws/${wid}/leftovers`);
  if (!$('#leftrows')) return;
  if (!left.length) { box.innerHTML = '<div class="mu">Nothing. Every process an agent started has ended.</div>'; return; }
  const where = (x) => (S.workspaces || []).find((w) => w.id === x.workspace);
  box.innerHTML = left.map((x) => {
    const w = where(x), title = x.title || 'a thread that is gone';
    const link = x.title && w ? `<a href="#/w/${esc(x.workspace)}/t/${esc(x.thread)}">${esc(title)}</a>` : esc(title);
    return `<div class="line leftrow"><span class="what"><code title="${esc(x.command)}">${esc(x.command)}</code>
      <span class="mu">${wid === 'zero' && w ? esc(w.name) + ' · ' : ''}${link} · since ${esc(when(x.since, true))} · ${x.mb} MB${x.count > 1 ? ` in ${x.count} processes` : ''}</span></span>
      <button class="fix" data-leftstop="${x.pid}" title="Stop it and everything it started">Stop</button></div>`;
  }).join('');
  box.querySelectorAll('[data-leftstop]').forEach((b) => {
    b.onclick = () => guard(async () => {
      b.disabled = true; b.textContent = 'Stopping…';
      try { await api(`/ws/${wid}/leftovers/${b.dataset.leftstop}/stop`, 'POST'); } finally { await leftoverDraw(); }
    });
  });
}
