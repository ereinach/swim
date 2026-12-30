/* Experiments and races (swim/experiment.py, swim/race.py).
   - experimentProposal: under the reply that proposes the measure, the command and its direction, edited in place and
     Started once (blockCard, blocks.js).
   - experimentCard: above the box while the thread is an experiment: how it stands, each try kept or reverted, Stop or
     Resume (thread.js).
   - raceCard: the race's card on its thread: the go-ahead with what it may cost, then how each entrant goes, and Pick
     to merge one (the others are archived without merging). Its standing is asked of the server when drawn (RACES).
   Loaded before core.js, whose helpers ($, esc, api, md, guard, S) it uses. */
'use strict';

const xnum = (n) => (n == null ? '–' : Number(n).toPrecision(6).replace(/\.?0+$/, '').replace(/\.?0+e/, 'e'));

function experimentProposal(t, m, i) {
  const p = m.experiment, e = t.experiment || {}, on = live(t, i) && e.state === 'proposing';
  if (!on) {
    return `<div class="block asked xprop"><div class="mu">Measure proposed: <code>${esc(p.cmd)}</code>, ${esc(p.better)} is better${e.cmd && e.cmd !== p.cmd ? ' (started with an edited one)' : ''}.</div></div>`;
  }
  return `<div class="block xprop" role="group" aria-label="The experiment's measure" data-xmid="${m.id}">
    <div class="lab">${esc(m.who)} proposes how to measure</div>
    <label class="xfield"><span>Command</span><input type="text" data-x="cmd" value="${esc(p.cmd)}" spellcheck="false"></label>
    <div class="xrow"><label class="xfield"><span>Better is</span><select data-x="better"><option value="lower"${p.better === 'lower' ? ' selected' : ''}>lower</option><option value="higher"${p.better === 'higher' ? ' selected' : ''}>higher</option></select></label>
      <label class="xfield"><span>Timeout (minutes)</span><input type="number" min="1" max="360" data-x="timeout" value="${esc(String(p.timeout || 30))}"></label></div>
    ${p.expect ? `<div class="note">It expects: ${esc(p.expect)}</div>` : ''}
    ${e.out ? `<div class="note">${esc(e.why || '')}</div><pre class="xout">${esc(e.out)}</pre>` : ''}
    <div class="inline"><button type="button" class="pill yes" data-xstart>Start the experiment</button></div>
    <div class="note">Swim runs the command now for the baseline, then after each turn: a better number keeps the commit, else the branch goes back to the best one. ${esc(String(e.budget || ''))} tries at most, and it ends after 5 in a row with no gain.</div></div>`;
}

const XSTATE = { baseline: 'Measuring the baseline', running: 'Running', paused: 'Paused', done: 'Ended' };
function experimentCard(t) {
  const e = t.experiment;
  if (!e || !e.state || e.state === 'proposing') return '';
  const tries = e.tries || [], kept = tries.filter((x) => x.kept).length;
  const gain = e.base != null && e.best != null && e.base !== 0 ? Math.round(((e.best - e.base) / Math.abs(e.base)) * 1000) / 10 : null;
  const head = `${XSTATE[e.state] || e.state}${e.measuring ? ' · measuring now' : ''}`;
  const rows = tries.slice().reverse().slice(0, 30).map((x) => `<tr class="${x.kept ? 'kept' : 'reverted'}"><td>${x.n}</td><td>${x.crash ? 'crash' : xnum(x.score)}</td>
    <td>${x.kept ? 'kept' : x.crash ? 'reverted (crash)' : 'reverted'}</td><td class="mu">${esc(x.what || '')}${x.sha ? ` <code>${esc(x.sha.slice(0, 7))}</code>` : ''}</td></tr>`).join('');
  return `<div class="block xcard" role="group" aria-label="Experiment">
    <div class="top"><b>Experiment</b> <span class="mu">${esc(head)}</span></div>
    <div class="xsum"><span><code>${esc(e.cmd || '')}</code>, ${esc(e.better || '')} is better</span>
      <span>Baseline <b>${xnum(e.base)}</b> · best <b>${xnum(e.best)}</b>${gain != null && tries.length ? ` (${gain > 0 ? '+' : ''}${gain}%)` : ''}</span>
      <span>${tries.length} of ${e.budget} tries · ${kept} kept</span></div>
    ${e.why ? `<div class="note">${esc(e.why)}</div>` : ''}
    ${rows ? `<table class="xtries"><thead><tr><th>#</th><th>Score</th><th></th><th>What it tried</th></tr></thead><tbody>${rows}</tbody></table>` : ''}
    <div class="inline">${e.state === 'running' || e.state === 'baseline' ? '<button type="button" class="pill" data-xstop>Stop</button>'
      : e.base != null ? `<button type="button" class="pill yes" data-xresume>${e.state === 'done' ? 'Run more tries' : 'Resume'}</button>` : ''}</div></div>`;
}

/* -------------------------------------------------------------- race */
const RACES = {};   /* thread id -> { at, data } */
const money = (v) => (v == null ? '?' : `$${Number(v).toFixed(2)}`);
function raceCard(t) {
  const r = t.race;
  if (!r || !r.state || r.state === 'dropped') return '';
  if (r.state === 'asked') {
    const x = r.estimate || {}, left = x.left || {};
    const cost = x.each == null ? `Swim has no cost of a thread here yet to go by: it starts counting with this race.`
      : `A thread here has cost about ${money(x.each)} lately (over ${x.threads}), a turn ${money(x.turn)}. ${x.n} entrants: about <b>${money(x.low)}</b>, up to <b>${money(x.high)}</b> if each carries on for ${x.most} turns.`;
    const win = Object.keys(left).length ? ` What is left now: ${Object.entries(left).map(([k, v]) => `${v}% of the ${k === 'five_hour' ? 'five-hour' : k === 'seven_day' ? 'weekly' : k.replace(/_/g, ' ')} window`).join(', ')}.` : '';
    return `<div class="block confirm" role="group" aria-label="Start the race">
      <div class="lab">Swim asks before</div><div class="q">Start a race of ${r.entrants.length}: ${r.entrants.map((e) => esc(e.label)).join(', ')}</div>
      <div class="details">Each gets this brief in a sub-thread on its own branch${r.experiment ? ', as an experiment' : ''}, and none merges: you pick the best when they are done.<br>${cost}${win}</div>
      <div class="inline"><button type="button" class="pill yes" data-racego>Go ahead</button><button type="button" class="pill" data-racedrop>Don't</button></div></div>`;
  }
  const got = RACES[t.id];
  if (!got || Date.now() - got.at > 15000) raceFetch(t);
  const rows = ((got && got.data.rows) || r.entrants).map((e) => `<tr>
    <td><b>${esc(e.label)}</b>${e.thread ? ` <a href="#/w/${esc(t.workspace)}/t/${esc(e.thread)}">open</a>` : ''}</td><td>${esc(e.state || '…')}</td>
    <td class="mu">${e.commits != null ? `${e.commits} commit${e.commits === 1 ? '' : 's'}${e.diff ? ', ' + esc(e.diff.replace(/ changed|\(\+\)|\(-\)/g, '').replace(/insertions?/, '+').replace(/deletions?/, '−')) : ''}` : ''}</td>
    <td class="mu">${e.checks && (e.checks.ok || e.checks.failed) ? `${e.checks.ok} passed${e.checks.failed ? `, ${e.checks.failed} failed` : ''}` : ''}${e.best != null ? ` best ${xnum(e.best)}` : ''}</td>
    <td class="mu">${e.cost != null ? money(e.cost) : ''}</td>
    <td>${r.state === 'picked' ? (r.winner === e.thread ? '<b>merged</b>' : '<span class="mu">archived</span>') : e.thread ? `<button type="button" class="pill${r.state === 'ended' ? ' yes' : ''}" data-racepick="${esc(e.thread)}" title="Merge this branch here and archive the others without merging">Pick</button>` : ''}</td></tr>
    ${e.said ? `<tr class="said"><td></td><td colspan="5" class="mu">${esc(e.said)}</td></tr>` : ''}`).join('');
  const head = r.state === 'running' ? 'Under way' : r.state === 'ended' ? 'Every entrant is done: pick the best' : 'Picked and merged';
  return `<div class="block xcard race" role="group" aria-label="Race"><div class="top"><b>Race</b> <span class="mu">${esc(head)}</span></div>
    <table class="xtries"><tbody>${rows}</tbody></table></div>`;
}

function raceFetch(t) {
  RACES[t.id] = { at: Date.now(), data: (RACES[t.id] || {}).data || {} };
  api(`/ws/${t.workspace}/threads/${t.id}/race`).then((d) => {
    const was = JSON.stringify((RACES[t.id] || {}).data);
    RACES[t.id] = { at: Date.now(), data: d };
    if (was !== JSON.stringify(d) && S.route && S.route.arg === t.id) { S.last = ''; thread(false); }
  }).catch(() => {});
}

document.addEventListener('click', (e) => {
  const x = e.target.closest && e.target.closest('[data-xstart], [data-xstop], [data-xresume], [data-racego], [data-racedrop], [data-racepick]');
  if (!x || x.disabled) return;
  const done = async () => { S.last = ''; await thread(false); };
  guard(async () => {
    x.disabled = true;
    try {
      if (x.matches('[data-xstart]')) {
        const b = x.closest('.block'), v = (k) => b.querySelector(`[data-x="${k}"]`).value;
        await api(bpath() + '/experiment/start', 'POST', { cmd: v('cmd'), better: v('better'), timeout: Number(v('timeout')) || 30 });
      } else if (x.matches('[data-xstop]')) await api(bpath() + '/experiment/stop', 'POST');
      else if (x.matches('[data-xresume]')) await api(bpath() + '/experiment/resume', 'POST');
      else if (x.matches('[data-racego]')) await api(bpath() + '/race/go', 'POST');
      else if (x.matches('[data-racedrop]')) await api(bpath() + '/race/drop', 'POST');
      else if (x.matches('[data-racepick]')) {
        await api(bpath() + '/race/pick', 'POST', { thread: x.dataset.racepick });
        delete RACES[S.route.arg];
      }
    } finally { x.disabled = false; await done(); }
  });
});

/* the loop's own message, one muted line (thread.js, as onward's) */
function xonward(o) {
  const x = o.experiment || {};
  if (x.resumed) return 'Experiment resumed';
  if (x.base !== undefined) return `Experiment started: baseline ${xnum(x.base)}`;
  return `Try ${o.n} of ${o.of}: ${x.crash ? 'a crash, reverted' : `${xnum(x.score)}, ${x.kept ? 'kept' : 'reverted'}`} · best ${xnum(x.best)}`;
}
