/* Mail rules Zero keeps without asking (mailrules.py). Two views of them:
   - in Zero's Inbox, a card with what Zero made, revised or removed this week, shown while there is something the
     owner has not seen, dismissed with a click (`#mailrules`, drawn by inbox.js's page);
   - in Zero's Preferences → Mail & calls, every rule of every workspace (`#wrules`, from prefs.js).
   Each line has Edit (its conditions in place, tested by the server before it is saved, refused with why), Remove,
   and in Preferences an on/off. Uses mail.js's ruleWords and MAIL_FIELD, and core.js's helpers. */
'use strict';

const MR = {};   /* `${wid}/${id}` -> { edit: the rule as edited, error: why it was refused } */
let MR_WEEK = null, MR_EVERY = null;

const mrKey = (x) => `${x.wid}/${x.id}`;
const mrCopy = (x) => JSON.parse(JSON.stringify(x));
/* What a rule caught; a click shows those conversations in a modal (mrShow). */
const mrCaught = (x) => {
  const words = `caught ${x.caught} conversation${x.caught === 1 ? '' : 's'}`;
  return x.caught ? `<button type="button" class="mrcaught" data-mrcaught="${esc(mrKey(x))}" title="See the mail this rule lets in">${words}</button>` : words;
};

/* The editor: title, all or any, one row per condition, why. */
function mrEditor(x) {
  const open = MR[mrKey(x)], r = open.edit;
  const sel = (k, opts, val, n) => `<select class="field" data-mrset="${k}" data-n="${n}">${Object.entries(opts).map(([v, l]) =>
    `<option value="${v}" ${v === val ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>`;
  return `<div class="routeedit mredit" data-mrkey="${esc(mrKey(x))}">
    <label>Title <input class="field" data-mrset="title" data-n="-1" value="${esc(r.title)}"></label>
    <label>Let mail in when ${sel('match', { all: 'all of these are true', any: 'any of these is true' }, r.match, -1)}</label>
    ${r.conditions.map((c, n) => `<div class="cond">${sel('field', MAIL_FIELD, c.field, n)}${sel('op', MAIL_OPS, c.op, n)}
      <input class="field" data-mrset="value" data-n="${n}" value="${esc(c.value)}" placeholder="value"><button type="button" class="pill" data-mrdrop="${n}" title="Remove this condition" aria-label="Remove this condition">×</button></div>`).join('')}
    <div><button type="button" class="pill" data-mrmore>Add a condition</button></div>
    <label>Why <input class="field" data-mrset="why" data-n="-1" value="${esc(r.why || '')}" placeholder="Why such mail belongs there, in a sentence"></label>
    <div class="mu">Not case-sensitive. Saving tests it on the mail Swim holds: it must agree with where mail was placed before, and not catch most mail.</div>
    ${open.error ? `<div style="color:var(--adv)">${esc(open.error)}</div>` : ''}
    <div class="inline"><button type="button" class="pill yes" data-mrsave>Save</button><button type="button" class="pill" data-mrcancel>Cancel</button></div></div>`;
}

const mrButtons = (x) => `<span class="inline"><button class="fix" data-mredit="${esc(mrKey(x))}">Edit</button><button class="fix adv" data-mrrm="${esc(mrKey(x))}">Remove</button></span>`;

/* A line of the week's card: the workspace, the conditions in words, what it caught, Edit and Remove. */
function mrWeekLine(x) {
  if (MR[mrKey(x)] && !x.gone) return mrEditor(x);
  const did = x.did === 'removed' ? `removed, after you moved “${esc(x.subject)}”`
    : x.did === 'revised' ? `revised, after you moved “${esc(x.subject)}”` : '';
  return `<div class="line mrline"><span><b>${esc(x.workspace)}</b> · ${ruleWords(x)}${x.gone ? '' : ` · <span class="mu">${mrCaught(x)}</span>`}${did ? ` · <span class="mu">${did}</span>` : ''}${!x.gone && !x.on ? ' · <span class="mu">off</span>' : ''}</span>
    ${x.gone ? (x.did === 'removed' ? '' : '<span class="mu">since removed</span>') : mrButtons(x)}</div>`;
}

/* The card above Zero's Inbox. */
async function mailRulesWeek() {
  const box = $('#mailrules');
  if (!box) return;
  MR_WEEK = await api('/mail/rules/week').catch(() => null);
  if (!$('#mailrules')) return;
  if (!MR_WEEK || !MR_WEEK.unseen || !MR_WEEK.lines.length) { box.innerHTML = ''; box.hidden = true; return; }
  box.hidden = false;
  const n = MR_WEEK.lines.length;
  box.innerHTML = `<div class="block mrcard" role="group" aria-label="New mail rules this week">
    <div class="mrhead"><div class="lab">New rules this week</div><button class="fix" data-mrseen title="Hide until Zero makes or changes another rule">Got it</button></div>
    <div class="mu">Zero placed mail between your workspaces and kept ${n === 1 ? 'this rule' : `these ${n} rules`}, so the same mail needs no model next time. Nothing to approve: change one that looks wrong.</div>
    ${MR_WEEK.lines.map(mrWeekLine).join('')}</div>`;
}

/* In Zero's Preferences: every rule of every workspace. */
async function mailRules(wid) {
  const box = $('#wrules');
  if (!box) return;
  if (wid !== 'zero') { box.hidden = true; return; }
  MR_EVERY = (await api('/mail/rules')).rules;
  box.hidden = false;
  box.innerHTML = `<h2>Mail rules</h2><div>${MR_EVERY.map((x) => MR[mrKey(x)] ? `<div style="padding:8px 0">${mrEditor(x)}</div>`
    : `<div class="line mrline" style="align-items:flex-start;padding:8px 0">
      <label class="inline" title="${x.on ? 'On: turn it off' : 'Off: turn it on'}"><input type="checkbox" data-mron="${esc(mrKey(x))}" ${x.on ? 'checked' : ''} aria-label="${x.on ? 'Turn off' : 'Turn on'} ${esc(x.title)}"></label>
      <div style="flex-grow:3"><b>${esc(x.workspace)}</b> · ${ruleWords(x)} · <span class="mu">${mrCaught(x)}</span>
        <div class="mu">${esc(x.title)} · ${x.zero ? 'made by Zero' : x.by === 'you' ? 'made by you' : `made by ${esc(x.by)}`} ${when(x.at)}${x.why ? ` · ${esc(x.why)}` : ''}</div></div>
      ${mrButtons(x)}</div>`).join('') || '<div class="mu">No rule yet.</div>'}</div>
    <div class="note">Mail of a mailbox several workspaces read goes where these rules say. What no rule places, Zero's sort places, and Zero then keeps the rule that would have placed it, when its test on the mail Swim holds passes. Your Right or Fix on a conversation wins over every rule, and revises or removes the rule that placed it wrongly.</div>`;
}

const mrFind = (key) => [...(MR_EVERY || []), ...((MR_WEEK || {}).lines || [])].find((x) => mrKey(x) === key);
const mrRedraw = () => Promise.all([mailRulesWeek(), $('#wrules') && !$('#wrules').hidden ? mailRules('zero') : null]);

document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-mrseen], [data-mredit], [data-mrrm], .mredit [data-mrdrop], .mredit [data-mrmore], .mredit [data-mrcancel], .mredit [data-mrsave]');
  if (!b || b.disabled) return;
  if (b.matches('[data-mrseen]')) return guard(async () => { await api('/mail/rules/seen', 'POST'); await mailRulesWeek(); });
  if (b.matches('[data-mredit]')) {
    const x = mrFind(b.dataset.mredit);
    if (x) MR[mrKey(x)] = { edit: mrCopy({ title: x.title, match: x.match, conditions: x.conditions, why: x.why || '' }) };
    return guard(mrRedraw);
  }
  if (b.matches('[data-mrrm]')) return guard(async () => {
    if (!confirm('Remove this rule? Mail it placed goes back to Zero, until the sort places it again.')) return;
    await api(`/mail/rules/${b.dataset.mrrm}`, 'DELETE'); await mrRedraw();
  });
  const key = b.closest('.mredit').dataset.mrkey, open = MR[key];
  if (!open) return;
  if (b.matches('[data-mrcancel]')) { delete MR[key]; return guard(mrRedraw); }
  if (b.matches('[data-mrdrop]')) { open.edit.conditions.splice(+b.dataset.mrdrop, 1); return guard(mrRedraw); }
  if (b.matches('[data-mrmore]')) { open.edit.conditions.push({ field: 'subject', op: 'contains', value: '' }); return guard(mrRedraw); }
  guard(async () => {
    b.disabled = true;
    try {
      await api(`/mail/rules/${key}`, 'POST', open.edit);
      delete MR[key];
    } catch (err) { open.error = err.message; } finally { b.disabled = false; await mrRedraw(); }
  });
});
/* The mail a rule catches, in a modal: each conversation with its messages (who, when, a snippet), the ones the rule
   catches marked, a click on one opening it in its workspace. */
async function mrShow(key) {
  const x = mrFind(key);
  if (!x) return;
  const box = overlay('mrmodal');
  const close = () => box.remove();
  box.onclick = (e) => { if (e.target === box) close(); };
  box.addEventListener('keydown', (e) => { if (e.key === 'Escape') close(); });
  box.innerHTML = `<div class="mailsheet" role="dialog" aria-modal="true" aria-labelledby="mrtitle">
    <div class="mailtop"><h2 id="mrtitle">${esc(x.title)}</h2><button class="icon" data-mrx aria-label="Close">×</button></div>
    <div class="mu"><b>${esc(x.workspace)}</b> · ${ruleWords(x)}</div>
    <div class="mrconvs"><div class="mu">Reading the mail…</div></div></div>`;
  box.querySelector('[data-mrx]').onclick = close;
  let got;
  try { got = await api(`/mail/rules/${key}/caught`); } catch (err) {
    box.querySelector('.mrconvs').innerHTML = `<div style="color:var(--adv)">${esc(err.message)}</div>`;
    return;
  }
  const n = got.conversations.length;
  box.querySelector('.mrconvs').innerHTML = `<div class="lab">${n ? `${n} conversation${n === 1 ? '' : 's'}` : 'It catches no mail Swim holds now.'}</div>
    ${got.conversations.map((c) => `<a class="mrconv" href="#/w/${esc(x.wid)}/m/${encodeURIComponent(c.key)}" title="Open it in ${esc(x.workspace)}">
      <div class="mrsubj"><b>${esc(c.subject)}</b><span class="mu">${c.messages.length > 1 ? `${c.messages.length} messages · ` : ''}${when(c.date)}</span></div>
      ${c.messages.slice(-3).map((m) => `<div class="mrmsg${m.hit ? ' hit' : ''}"${m.hit ? ' title="The rule catches this message"' : ''}>
        <span class="mrfrom">${esc(m.from)}</span><span class="mu">${esc(m.snippet)}</span></div>`).join('')}
      ${c.messages.length > 3 ? `<div class="mu mrmore">and ${c.messages.length - 3} earlier</div>` : ''}</a>`).join('')}`;
  box.querySelectorAll('.mrconv').forEach((a) => a.addEventListener('click', close));
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-mrcaught]');
  if (b) guard(() => mrShow(b.dataset.mrcaught));
});

/* What is typed in the editor is kept as typed, so a redraw loses nothing. */
document.addEventListener('input', (e) => {
  const ed = e.target.closest('.mredit'), k = e.target.dataset.mrset;
  if (!ed || !k) return;
  const open = MR[ed.dataset.mrkey], n = +e.target.dataset.n;
  if (open) (n < 0 ? open.edit : open.edit.conditions[n])[k] = e.target.value;
});
document.addEventListener('change', (e) => {
  const c = e.target.closest('[data-mron]');
  if (!c) return;
  guard(async () => {
    try { await api(`/mail/rules/${c.dataset.mron}`, 'POST', { on: c.checked }); } catch (err) { alert(err.message); }
    await mrRedraw();
  });
});
