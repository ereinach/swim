/* Habits: "when this Swim action happens, do that" (habits.py), in a workspace's Preferences.
   Each is a record of the habit type, off until the owner turns it on. Zero's habits marked
   "everywhere" are listed in every workspace. Swim suggests a few, added with a click.
   Loaded before core.js, whose helpers ($, esc, api, guard, S) it uses when the section is drawn. */
'use strict';

const HB = { actions: {}, suggested: [], mine: [] };
const DO = { run: 'Run', remind: 'Remind the agent', ask: 'Ask the agent', tell: 'Alert you' };
const hpath = (wid) => `/ws/${wid}/records/habit`;

function habitsHTML() {
  return `<section class="stack" id="habits"><h2>Habits</h2><div id="hlist"></div><div id="hsuggest"></div>
    <div class="note">A habit is: when a Swim action happens, do something by itself. Run a command (no model), remind the agent on its next turn, ask the agent for a turn, or alert you. A habit that an agent proposes stays off until you turn it on here. What a habit does never sets off another habit.</div></section>`;
}

async function habitsDraw(w) {
  const [meta, own, all] = await Promise.all([api('/habits/actions'), api(hpath(w.id)), w.id === 'zero' ? [] : api(hpath('zero'))]);
  HB.actions = meta.actions;
  const shared = all.filter((r) => r.fields.everywhere);
  const row = (r, ws) => { const f = r.fields; return `<label class="line check"><input class="fix" type="checkbox" data-hon="${esc(ws)}/${esc(r.id)}" ${f.on ? 'checked' : ''}${ws !== w.id ? ' disabled' : ''}>
    <span class="on">${esc(f.title)}${f.everywhere ? ' · everywhere' : ''}${f.agent ? ` · ${esc(f.agent)}` : ''}</span>
    <span class="mu" style="flex-grow:3">When ${esc(HB.actions[f.when] || f.when)}${f.match ? ` and it matches <code>${esc(f.match)}</code>` : ''}: ${esc(DO[f.do])} <code>${esc(f.what)}</code></span>
    ${ws === w.id ? `<button type="button" class="adv" data-hdel="${esc(r.id)}" aria-label="Remove ${esc(f.title)}" title="Remove">✕</button>` : ''}</label>`; };
  const have = new Set([...own, ...shared].map((r) => r.fields.title));
  $('#hlist').innerHTML = [...own.map((r) => row(r, w.id)), ...shared.map((r) => row(r, 'zero'))].join('') || '<div class="mu" style="padding:8px 0">No habit yet.</div>';
  const left = meta.suggested.filter((s) => !have.has(s.title));
  $('#hsuggest').innerHTML = left.length ? `<div class="label mu" style="padding:12px 0 4px">Suggested</div>${left.map((s, k) => `<div class="line"><span class="on">${esc(s.title)}</span>
    <span class="mu" style="flex-grow:3">When ${esc(meta.actions[s.when])}: ${esc(DO[s.do])} <code>${esc(s.what)}</code></span><button type="button" class="outline" data-hadd="${k}">Add</button></div>`).join('')}` : '';
  HB.suggested = left;
}

function habitsBind(w) {
  habitsDraw(w);
  $('#habits').addEventListener('change', (e) => {
    const b = e.target.closest('[data-hon]');
    if (b) { const [ws, id] = b.dataset.hon.split('/'); guard(async () => { await api(`${hpath(ws)}/${id}`, 'PATCH', { fields: { on: b.checked } }); await habitsDraw(w); }); }
  });
  $('#habits').addEventListener('click', (e) => {
    const add = e.target.closest('[data-hadd]'), del = e.target.closest('[data-hdel]');
    if (add) guard(async () => { await api(hpath(w.id), 'POST', { fields: HB.suggested[+add.dataset.hadd] }); await habitsDraw(w); });
    if (del && confirm('Remove this habit?')) guard(async () => { await api(`${hpath(w.id)}/${del.dataset.hdel}`, 'DELETE'); await habitsDraw(w); });
  });
}
