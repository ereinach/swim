/* The two sliders of Preferences → Agents: how far the agent goes by itself.
   Tools: what it does on this computer without asking (the permission modes, store.py; four notches, Careful to Free).
   H2H, human to human: what it does in the owner's name toward people (swim/h2h.py; Off to Autonomous, the last two
   shown but not built). A slider is a radio group drawn as a track with a dot per notch (`notches`): the notches up to
   the one picked are lit, one that cannot be picked is dimmed and says why. Loaded before prefs.js, which draws them. */
'use strict';

const TOOL_NOTCHES = [
  ['acceptEdits', 'Careful', 'It edits files in the thread\'s folder and asks you before anything else, as set under Tools below.'],
  ['auto', 'Balanced', 'Claude Code\'s own judge passes routine work and stops what looks out of line. Swim always asks you before anything that cannot be taken back: deleting, pushing, publishing or deploying, sending data out, writing outside the thread\'s folder, or a connection that sends, pays or deletes. It also asks before Main changes Swim itself beyond what it is taught to do, such as merging a thread, answering an approval or changing these preferences.'],
  ['bypassPermissions', 'Broad', 'It asks only before deleting production data: rows or tables of a database, infrastructure, a remote\'s history or a repository, data on another server or through a connection, or something in Swim. Deleting files on this computer is not asked.'],
  ['evil', 'Free', 'It never asks anything, not even before deleting production data, organizing your accounts or changing these preferences.'],
];
const H2H_NOTCHES = [
  ['off', 'Off', 'Nothing by itself: the agent writes a reply when you ask for one.'],
  ['drafts', 'Drafts', 'When someone linked to this workspace in People waits for your reply to their email, the agent prepares it in a thread and you are told it is ready. You read it, change it and send it yourself: nothing leaves without your click.'],
  ['routine', 'Sends routine', 'Not built yet. It would also send what is routine (a time confirmed, a document asked for) and keep the rest for you.', true],
  ['auto', 'Autonomous', 'Not built yet. It would answer by itself and tell you after.', true],
];

/* `stops`: [value, label, what it means, cannot be picked]. `value` may be none of them (an older mode): no notch is lit. */
function notches(id, label, stops, value, dim) {
  const at = stops.findIndex((s) => s[0] === value);
  return `<div class="notches ${dim ? 'follows' : ''}" id="${id}" role="radiogroup" aria-label="${esc(label)}">${stops.map((s, i) =>
    `<button type="button" role="radio" class="notch ${i === at ? 'at' : ''} ${at >= 0 && i <= at ? 'lit' : ''}" data-notch="${esc(s[0])}" aria-checked="${i === at}" ${s[3] ? 'aria-disabled="true"' : ''} title="${esc(s[2])}"><i></i><b>${esc(s[1])}</b></button>`).join('')}</div>`;
}
const notchSay = (stops, value) => (stops.find((s) => s[0] === value) || [])[2] || '';
/* a click on a notch that can be picked calls `pick(value)`; the arrow keys move between them */
function notchesWire(id, pick) {
  const box = $('#' + id);
  if (!box) return;
  const all = [...box.querySelectorAll('.notch')];
  all.forEach((b, i) => {
    b.onclick = () => { if (b.getAttribute('aria-disabled') !== 'true' && b.getAttribute('aria-checked') !== 'true') pick(b.dataset.notch); };
    b.onkeydown = (e) => {
      const to = e.key === 'ArrowRight' ? all[i + 1] : e.key === 'ArrowLeft' ? all[i - 1] : null;
      if (to) { e.preventDefault(); to.focus(); }
    };
  });
}

/* The sliders of a workspace (`zero`: Settings, whose Tools notch is every workspace's unless it picks its own). */
function slidersHtml(w, zero) {
  const p = S.settings.preferences, own = !zero && w.permission_mode, mode = own || p.permission_mode;
  const old = !TOOL_NOTCHES.some((s) => s[0] === mode);   /* set before the slider: kept until the owner picks a notch */
  const tools = `<div class="slide"><div class="slidehead"><span class="on">Tools</span><span class="mu">what the agent does on this computer without asking</span>
      ${zero ? '' : `<label class="check slidefollow"><input type="checkbox" id="toolsfollow" ${own ? '' : 'checked'}>Same as Zero</label>`}</div>
    ${notches('tools', 'Tools: what the agent does without asking', TOOL_NOTCHES, mode, !zero && !own)}
    <div class="note">${old ? `It is on an older mode, <b>${esc(modeText(mode))}</b>, which stays until you pick a notch.` : esc(notchSay(TOOL_NOTCHES, mode))} Main still works on its own branch, so the folder changes only when you merge.</div>${furtherLine(w, zero, mode)}</div>`;
  if (zero) return `<div class="slides">${tools}</div>`;
  const level = w.h2h || 'off';
  return `<div class="slides two">${tools}
    <div class="slide"><div class="slidehead"><span class="on">H2H</span><span class="mu">what the agent does in your name toward people</span></div>
    ${notches('h2h', 'H2H: what the agent does in your name toward people', H2H_NOTCHES, level)}
    <div class="note" id="h2hsay">${esc(notchSay(H2H_NOTCHES, level))}${level === 'drafts' ? ' Mail only, from now on: nothing that came in before is answered. Each reply prepared is one turn of the agent, six an hour at most.' : ''}</div></div></div>`;
}
/* The tools saved as Always accept here that still run without asking where the notch picked would ask first
   (permissions.further): said under the slider, with the button that sets them back to ask. */
function furtherLine(w, zero, mode) {
  const n = toolsFurther(w, zero, mode).length;
  if (!n) return '';
  return `<div class="note further" id="toolsfurther">${n === 1 ? '1 tool you allowed in threads still runs' : n + ' tools you allowed in threads still run'} without asking at this level. <button type="button" class="fix" id="askagain">Make them ask again</button></div>`;
}
function slidersWire(w, zero, c) {
  const again = $('#askagain');
  if (again) again.onclick = () => guard(async () => { await api(`/ws/${zero ? 'zero' : w.id}/tools/ask-again`, 'POST', {}); await c.again(); });
  if (zero) return notchesWire('tools', (v) => guard(async () => { await api('/preferences', 'PUT', { permission_mode: v }); await c.again(); }));
  notchesWire('tools', (v) => c.save({ permission_mode: v }));
  $('#toolsfollow').onchange = (e) => c.save({ permission_mode: e.target.checked ? '' : S.settings.preferences.permission_mode });
  notchesWire('h2h', (v) => c.save({ h2h: v }));
  $('#h2h').querySelectorAll('[aria-disabled="true"]').forEach((b) => { b.onmouseenter = b.onfocus = () => { $('#h2hsay').textContent = b.title; }; });
}
