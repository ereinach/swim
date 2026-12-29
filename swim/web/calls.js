/* Calls: a recorded call, shown in its thread in Zero as the chat it was, cleaned up and its speakers named (calls.py): the owner ("Me")
   on the right, the others on the left. Words the transcription could not settle are marked;
   Zero's Main asks about them at the end of its reply. The others are each linked to their page in People when found there. The recorder's notes and the brief Zero's Main got fold away below. */
'use strict';

/* A word the transcription could not settle, marked where it stands, with what was heard: Main asks about it below. */
function unsureMarks(text, words) {
  let out = esc(text);
  for (const u of words) {
    out = out.replace(esc(u.guess), `<mark class="unsure" title="${esc(`Heard "${u.heard}"${u.options.length ? `; or ${u.options.join(', ')}` : ''}${u.why ? `. ${u.why}` : ''}`)}">${esc(u.guess)}</mark>`);
  }
  return out;
}

const ME = new Set(['me', 'you', 'microphone']);

/* A question Zero's Main asks about one of those words (blocks.js): found by the guess, written as it is among the
   options. It shows the sentence the word stands in, the word marked, and the guess is the field's first answer. */
function callWord(t, q) {
  const c = ((t.messages || [])[0] || {}).call;
  if (!c || !(c.unsure || []).length) return null;
  const key = (s) => (s || '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  const labels = q.options.map((o) => key(o.label)), same = (x) => labels.includes(key(x.guess));
  const u = c.unsure.find(same) || c.unsure.find((x) => labels.some((l) => l.length > 7 && key(x.guess).includes(l)));   /* or a part of it */
  const said = u && c.chat[u.turn], text = said ? said.text : '', at = text.indexOf(u && u.guess);
  if (at < 0) return null;
  const end = at + u.guess.length, stop = /[.!?…]$/.test(u.guess) ? -1 : text.slice(end).search(/[.!?…](\s|$)/);
  const from = Math.max(0, ...[...text.slice(0, at).matchAll(/[.!?…]\s+/g)].map((x) => x.index + x[0].length));
  const to = /[.!?…]$/.test(u.guess) ? end : stop < 0 ? text.length : end + stop + 1;   /* the sentences it stands in */
  const who = (x) => ME.has((x.who || '').toLowerCase()) ? 'You' : x.who || 'Someone', before = !from && c.chat[u.turn - 1];
  const asked = before ? before.text.split(/(?<=[.!?…])\s+/).filter(Boolean).pop() : '';   /* a turn of its own: the line it answers */
  return { guess: u.guess, html: `<blockquote class="callword">${asked ? `<div class="mu">${esc(who(before))}: ${esc(asked)}</div>` : ''}
    <span class="mu">${esc(who(said))}, turn ${u.turn + 1}${u.heard && key(u.heard) !== key(u.guess) ? ` · heard “${esc(u.heard)}”` : ''}</span>
    <div>${from ? '… ' : ''}${esc(text.slice(from, at))}<mark>${esc(u.guess)}</mark>${esc(text.slice(end, to))}${to < text.length ? ' …' : ''}</div></blockquote>` };
}

function callChat(t, m, last) {
  const c = m.call;
  const lines = c.chat.map((x, n) => {
    if (x.eyes) return `<div class="calleyes mu">${esc(x.text)}</div>`;   /* where the owner looked, in a call with the voice */
    const mine = ME.has((x.who || '').toLowerCase());
    const pid = (c.speakers || {})[x.who], name = esc(mine ? 'You' : x.who || 'Someone');
    return `<div class="said ${mine ? 'mine' : ''}"><div class="by mu">${pid ? `<a href="${base()}/people/${esc(pid)}">${name}</a>` : name}</div><div class="body">${unsureMarks(x.text, (c.unsure || []).filter((u) => u.turn === n))}</div></div>`;
  }).join('');
  return `<div class="msg call ${last}">
    <div class="who">${Life.face(c.recorder, { size: 20 })}<b>${esc(c.title || 'Call')}</b><span class="mu">${esc(c.recorder)}${c.date ? ' · ' + esc(c.date) : ''} · ${hour(m.time)}</span></div>
    <div class="chat">${lines || '<div class="mu">No transcript.</div>'}</div>
    ${c.notes ? `<details><summary class="mu">${esc(c.recorder)}'s notes</summary><div class="body">${md(c.notes)}</div></details>` : ''}
    ${c.agent ? callWork(c) : `${routeCard(t, c)}
    <details><summary class="mu">What Main in Zero was asked</summary><div class="body">${md(m.text.split('\n## Notes')[0])}</div></details>`}</div>`;
}

/* A call with Swim's voice: the threads started from it, each with the passage where it was asked. */
function callWork(c) {
  const work = c.work || [];
  return work.length ? `<div class="mu callwork">Started: ${work.map((w) => `<a href="#/w/${esc(w.workspace)}/t/${esc(w.id)}">${esc(wsName(w.workspace))}${w.into ? ' (into a thread)' : ''}</a>`).join(', ')}</div>` : '';
}

/* ------------------------------------------------------------ routes */
/* Where the call went, with Right and Fix; then the route learned from the answer, with Add and Skip (callroutes.py). */
const CR = {};   /* per thread: the Fix checklist while it is open, { picks: Set } */
const wsName = (id) => id === 'zero' ? 'Zero' : ((S.workspaces.find((w) => w.id === id) || {}).name || id);
const names = (ids) => ids.map(wsName).join(', ');

function routeCard(t, c) {
  if (t.running && !c.verdict) return '';
  const went = c.stayed ? ['zero'] : [...new Set((t.started || []).map((x) => x.workspace))];
  const by = (c.routes || []).length ? `<span class="mu"> · by your route${c.routes.length > 1 ? 's' : ''} ${c.routes.map((r) => `“${esc(r.title)}”`).join(', ')}</span>` : '';
  if (!c.verdict) {
    const fix = CR[t.id];
    if (fix) return `<div class="block route" role="group" aria-label="Where this call belongs"><div class="lab">Where does this call belong?</div>
      <div class="picks">${[{ id: 'zero', name: 'Stays in Zero' }, ...S.workspaces.filter((w) => w.id !== 'zero')].map((w) =>
        `<label><input type="checkbox" data-routepick="${esc(w.id)}" ${fix.picks.has(w.id) ? 'checked' : ''}> ${esc(w.name)}</label>`).join('')}</div>
      <div class="inline"><button type="button" class="pill yes" data-routesave ${fix.picks.size ? '' : 'disabled'}>Save</button><button type="button" class="pill" data-routecancel>Cancel</button></div></div>`;
    return `<div class="block route" role="group" aria-label="Where this call went"><div class="lab">${went[0] === 'zero' ? 'Kept in Zero' : `Sent to ${esc(names(went))}`}${by}</div>
      <div class="inline"><button type="button" class="pill yes" data-routeright="${esc(went.join(','))}">Right</button><button type="button" class="pill" data-routefix="${esc(went.join(','))}">Fix</button></div></div>`;
  }
  const p = c.proposal, v = `<div class="lab">${c.verdict.to[0] === 'zero' ? 'Stays in Zero' : `Belongs to ${esc(names(c.verdict.to))}`}</div>`;
  const open = CR[t.id] || {};
  let more = '';
  if (!p) more = '<div class="mu">Your routes already send it there.</div>';
  else if (p.pending) more = `<div class="mu">${p.asked ? `Learning another route from what you said: “${esc(p.asked)}”…` : 'Learning a route from it…'}</div>`;
  else if (p.failed) more = `<div class="mu">No route could be learned from it${p.asked ? ` after “${esc(p.asked)}”` : ''}: ${esc(p.failed)}</div>
    <div class="inline"><button type="button" class="pill" data-routediscuss>Discuss in a thread</button></div>`;
  else if (p.done) more = `<div class="mu">${p.done === 'add' ? 'Route added: calls like this one go there from now on.' : 'Route skipped.'}</div>`;
  else if (open.edit) more = routeEditor(open.edit, t.id);
  else {
    const tested = !p.edited ? (p.asked ? `<div class="mu">Made again from what you said: “${esc(p.asked)}”</div>` : '')
      : p.test && p.test.ok ? `<div class="mu">Your version. It catches ${p.test.matches} of the calls you sorted.</div>`
      : `<div class="warn">Your version: ${esc((p.test || {}).why || 'not tested')}. You can still add it.</div>`;
    more = `<div class="rule">${ruleLine(p.rule)}${p.rule.why ? `<div class="mu">${esc(p.rule.why)}</div>` : ''}</div>${tested}
    ${open.ask ? `<textarea class="field" data-routeask rows="2" placeholder="What should change? For example: only calls with Simon, not every call that names Open Brief">${esc(open.ask.text)}</textarea>
      <div class="inline"><button type="button" class="pill yes" data-routeasksend>Make it again</button><button type="button" class="pill" data-routecancel>Cancel</button></div>`
    : `<div class="inline"><button type="button" class="pill yes" data-routeadd="add">Add route</button><button type="button" class="pill" data-routeedit>Edit</button><button type="button" class="pill" data-routeasking>Change it in words</button><button type="button" class="pill" data-routediscuss>Discuss in a thread</button><button type="button" class="pill" data-routeadd="skip">Skip</button></div>`}`;
  }
  return `<div class="block route" role="group" aria-label="Where this call belongs">${v}${more}</div>`;
}

/* A route in one line: its title, its conditions, where it sends. */
const ruleLine = (r) => `<b>${esc(r.title)}</b> <span class="mu">${r.match === 'any' ? 'any of' : ''} ${r.conditions.map((x) => `${esc(FIELD[x.field] || x.field)} ${esc(OP[x.op] || x.op)} “${esc(x.value)}”`).join(r.match === 'any' ? ', ' : ' and ')} → ${esc(names(r.to))}</span>`;
const FIELD = { who: 'who is', address: 'address', domain: 'domain', title: 'title', said: 'what was said' };
const OP = { is: 'is', contains: 'contains', ends_with: 'ends with' };
const FIELDS_HELP = { who: 'a name of someone on the call', address: 'their email address', domain: 'the domain of an address', title: "the call's title", said: 'words said in the call' };

/* A route, editable: its title, all or any, one row per condition, and (for a route already kept) where it sends.
   Its state is CR[key].edit: the call's thread id on the card, `route:<id>` in Preferences. */
function routeEditor(r, key, to) {
  const sel = (k, opts, val, n) => `<select class="field" data-routeset="${k}" data-n="${n}">${Object.entries(opts).map(([v, l]) =>
    `<option value="${v}" ${v === val ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>`;
  const fields = Object.fromEntries(Object.keys(FIELD).map((k) => [k, `${k}: ${FIELDS_HELP[k]}`]));
  const picks = to ? `<div class="mu">Sends to</div><div class="picks">${[{ id: 'zero', name: 'Stays in Zero' }, ...S.workspaces.filter((w) => w.id !== 'zero')].map((w) =>
    `<label><input type="checkbox" data-routeto="${esc(w.id)}" ${r.to.includes(w.id) ? 'checked' : ''}> ${esc(w.name)}</label>`).join('')}</div>`
    : `<div class="mu">Sends to ${esc(names(r.to))}.</div>`;
  return `<div class="routeedit" data-routekey="${esc(key)}">
    <label>Title <input class="field" data-routeset="title" data-n="-1" value="${esc(r.title)}"></label>
    <label>Catch a call when ${sel('match', { all: 'all of these are true', any: 'any of these is true' }, r.match, -1)}</label>
    ${r.conditions.map((x, n) => `<div class="cond">${sel('field', fields, x.field, n)}${sel('op', OP, x.op, n)}
      <input class="field" data-routeset="value" data-n="${n}" value="${esc(x.value)}" placeholder="value"><button type="button" class="pill" data-routedrop="${n}" title="Remove this condition" aria-label="Remove this condition">×</button></div>`).join('')}
    <div><button type="button" class="pill" data-routemore>Add a condition</button></div>
    <label>Why <input class="field" data-routeset="why" data-n="-1" value="${esc(r.why || '')}" placeholder="Why such calls go there, in a sentence"></label>
    ${picks}<div class="mu">Not case-sensitive. Saving tests it on the calls you sorted.</div>
    <div class="inline"><button type="button" class="pill yes" data-routeeditsave ${r.to.length ? '' : 'disabled'}>Save</button><button type="button" class="pill" data-routecancel>Cancel</button></div></div>`;
}
const copy = (x) => JSON.parse(JSON.stringify(x));
/* Redraw where an editor stands: the call's thread, or the routes in Preferences. */
const redrawOf = (key) => key.startsWith('route:') ? callRoutes('zero') : (S.last = '', thread(false));

/* A thread in Zero to talk over how calls like this one are sorted, with all Main needs to start. */
async function routeDiscuss(t, c) {
  const p = c.proposal || {}, r = p.rule;
  const text = [`Let's talk about how calls like “${c.title || t.title}” are routed. I may want to change the rule, or the way routes are learned.`,
    `The call: [${c.title || t.title}](swim:thread/zero/${t.id}). I said it belongs to ${names(c.verdict.to)} (${c.verdict.to.join(', ')}).`,
    r ? `The route proposed from it:\n\n\`\`\`json\n${JSON.stringify({ title: r.title, match: r.match, conditions: r.conditions, to: r.to, why: r.why }, null, 2)}\n\`\`\`` : `No route could be learned from it: ${p.failed || 'none proposed'}.`,
    'Routes are records of type `route` in Zero (`/api/ws/zero/records/route`); the calls I sorted, which a route is tested on, are in Zero\'s `.swim/runs/calls/taught.json`. A condition\'s field is who, address, domain, title or said; its op is, contains or ends_with; match is all or any. Once we agree, write the route, or change one that is there. How routes are learned (the step\'s prompt, the tests) is Swim\'s code, `swim/callroutes.py`: changing it is work for the Swim workspace.'].join('\n\n');
  const made = await api('/ws/zero/threads', 'POST', { text });
  go(`#/w/zero/t/${made.id}`);
}

/* The editor's own buttons, on the card or in Preferences. */
document.addEventListener('click', (e) => {
  const x = e.target.closest('.routeedit [data-routedrop], .routeedit [data-routemore], .routeedit [data-routecancel], .routeedit [data-routeeditsave]');
  if (!x || x.disabled) return;
  e.stopImmediatePropagation();
  const key = x.closest('.routeedit').dataset.routekey, open = CR[key];
  if (!open) return;
  if (x.matches('[data-routecancel]')) { delete CR[key]; return guard(() => redrawOf(key)); }
  if (x.matches('[data-routedrop]')) { open.edit.conditions.splice(+x.dataset.routedrop, 1); return guard(() => redrawOf(key)); }
  if (x.matches('[data-routemore]')) { open.edit.conditions.push({ field: 'title', op: 'contains', value: '' }); return guard(() => redrawOf(key)); }
  guard(async () => {
    x.disabled = true;
    try {
      if (!key.startsWith('route:')) { await api(`/calls/${key}/proposal`, 'POST', { do: 'edit', rule: open.edit }); delete CR[key]; return; }
      const f = { ...open.edit, conditions: open.edit.conditions.map((c) => ({ ...c, value: c.value.trim() })).filter((c) => c.value) };
      await api(`/ws/zero/records/route/${key.slice(6)}`, 'PATCH', { fields: { title: f.title, match: f.match, conditions: f.conditions, to: f.to, why: f.why } });
      CR[key] = { tested: await api('/calls/routes/check', 'POST', f) };
    } finally { x.disabled = false; await redrawOf(key); }
  });
}, true);

document.addEventListener('click', (e) => {
  const x = e.target.closest('[data-routeright], [data-routefix], [data-routesave], [data-routecancel], [data-routeadd], [data-routeedit], [data-routeasking], [data-routeasksend], [data-routediscuss]');
  if (!x || x.disabled || !S.thread) return;
  const t = S.thread, tid = t.id, c = ((t.messages || [])[0] || {}).call || {}, redraw = () => { S.last = ''; return thread(false); };
  if (x.matches('[data-routefix]')) { CR[tid] = { picks: new Set(x.dataset.routefix.split(',').filter(Boolean)) }; return guard(redraw); }
  if (x.matches('[data-routecancel]')) { delete CR[tid]; return guard(redraw); }
  if (x.matches('[data-routeedit]')) { CR[tid] = { edit: copy(c.proposal.rule) }; return guard(redraw); }
  if (x.matches('[data-routeasking]')) { CR[tid] = { ask: { text: '' } }; return guard(async () => { await redraw(); document.querySelector('[data-routeask]')?.focus(); }); }
  if (x.matches('[data-routediscuss]')) return guard(async () => { x.disabled = true; try { await routeDiscuss(t, c); } finally { x.disabled = false; } });
  const send = (path, body) => guard(async () => { x.disabled = true; try { await api(`/calls/${tid}/${path}`, 'POST', body); delete CR[tid]; } finally { await redraw(); } });
  if (x.matches('[data-routeright]')) return send('route', { to: x.dataset.routeright.split(',') });
  if (x.matches('[data-routesave]')) return send('route', { to: [...CR[tid].picks] });
  if (x.matches('[data-routeasksend]')) { const asked = CR[tid].ask.text.trim(); return asked ? send('proposal', { do: 'revise', asked }) : undefined; }
  if (x.matches('[data-routeadd]')) return send('proposal', { do: x.dataset.routeadd });
});
/* What is typed in the editor or the words is kept as typed, so a redraw of the thread loses nothing. */
document.addEventListener('input', (e) => {
  const ed = e.target.closest('.routeedit'), k = e.target.dataset.routeset;
  if (ed && k) { const open = CR[ed.dataset.routekey], n = +e.target.dataset.n; if (open && open.edit) (n < 0 ? open.edit : open.edit.conditions[n])[k] = e.target.value; return; }
  const tid = S.thread && S.thread.id, open = tid && CR[tid];
  if (open && open.ask && e.target.matches('[data-routeask]')) open.ask.text = e.target.value;
});
/* Where a route sends, in Preferences: Zero alone, or projects. */
document.addEventListener('change', (e) => {
  const c = e.target.closest('.routeedit [data-routeto]');
  if (!c) return;
  const key = c.closest('.routeedit').dataset.routekey, open = CR[key];
  if (!open || !open.edit) return;
  const id = c.dataset.routeto, to = open.edit.to.filter((w) => w !== id && (id === 'zero' ? false : w !== 'zero'));
  open.edit.to = c.checked ? [...to, id] : to;
  guard(() => redrawOf(key));
});
document.addEventListener('change', (e) => {
  const c = e.target.closest('[data-routepick]');
  if (!c || !S.thread || !CR[S.thread.id] || !CR[S.thread.id].picks) return;
  const p = CR[S.thread.id].picks, id = c.dataset.routepick;
  if (c.checked) { if (id === 'zero') p.clear(); else p.delete('zero'); p.add(id); } else p.delete(id);
  S.last = ''; guard(() => thread(false));
});

/* In Zero's Preferences: the call routes, each with its rule and why, to edit or remove. */
let ROUTES = [];
async function callRoutes(wid) {
  const box = $('#wroutes');
  if (!box) return;
  if (wid !== 'zero') { box.hidden = true; return; }
  ROUTES = await api('/ws/zero/records/route');
  box.hidden = false;
  box.innerHTML = `<h2>Call routes</h2><div>${ROUTES.map((r) => { const f = r.fields, open = CR[`route:${r.id}`] || {}, t = open.tested;
    if (open.edit) return `<div style="padding:8px 0">${routeEditor(open.edit, `route:${r.id}`, true)}</div>`;
    return `<div class="line" style="align-items:flex-start;padding:8px 0">
      <div>${ruleLine(f)}${f.why ? `<div class="mu">${esc(f.why)}</div>` : ''}
        ${t ? `<div class="${t.ok ? 'mu' : 'warn'}" style="${t.ok ? '' : 'color:var(--adv)'}">${t.ok ? `Saved. It catches ${t.matches} of the calls you sorted.` : `Saved, but ${esc(t.why)}.`}</div>` : ''}</div>
      <span class="inline"><button class="fix" data-editroute="${esc(r.id)}">Edit</button><button class="fix adv" data-rmroute="${esc(r.id)}">Remove</button></span></div>`; }).join('') || '<div class="mu">No route yet.</div>'}</div>
    <div class="note">Recorded calls come to Zero. A route sends calls like one you sorted to the projects you said; Zero's Main still adds what a route misses. A route that keeps calls in Zero saves Main a turn. Routes are learned from Right and Fix on each call; edit one that sends calls to the wrong place.</div>`;
  box.querySelectorAll('[data-editroute]').forEach((b) => { b.onclick = () => {
    const r = ROUTES.find((x) => x.id === b.dataset.editroute), f = r.fields;
    CR[`route:${r.id}`] = { edit: copy({ title: f.title, match: f.match, conditions: f.conditions, to: f.to, why: f.why || '' }) };
    guard(() => callRoutes(wid));
  }; });
  box.querySelectorAll('[data-rmroute]').forEach((b) => { b.onclick = () => guard(async () => {
    if (!confirm('Remove this route?')) return;
    await api(`/ws/zero/records/route/${b.dataset.rmroute}`, 'DELETE'); await callRoutes(wid);
  }); });
}
