'use strict';

/* ------------------------------------------------- approvals and tool preferences
   When Main needs a tool that is not already accepted, its call waits and the thread
   shows these buttons. "Always" and "Never" are saved for the workspace; every tool's
   preference can be changed under Agents (this workspace) and Settings (everywhere). */
function approval(a, _, all = []) {
  const spoken = a.word ? `<div class="note">In the voice session, saying <b>${esc(a.word)}</b> accepts it once.</div>` : '';   /* voice.js */
  const others = all.filter((x) => x.tool === a.tool && x.id !== a.id).length;
  const b = (answer, label, cls = '') => `<button class="${cls}" data-approve="${answer}" data-aid="${esc(a.id)}">${label}</button>`;
  /* A call that cannot be taken back (Balanced, or deleting production data in Broad) is accepted one at a time. */
  if (a.risk) return `<div class="approval risky" role="group" aria-label="${esc(agentName())} asks for your approval">
    <div class="on">${esc(agentName())} wants to use ${esc(a.tool)}. ${esc(a.risk)}</div>
    ${a.what ? `<pre><code>${esc(a.what)}</code></pre>` : ''}
    <div class="inline">${b('once', 'Accept', 'yes')}${b('deny', 'Don\'t accept')}</div>
    <div class="note">This is asked even for a tool you always accept, because it cannot be undone. Each one is asked on its own.</div>${spoken}</div>`;
  return `<div class="approval" role="group" aria-label="${esc(agentName())} asks for your approval">
    <div class="on">${esc(agentName())} wants to use ${esc(a.tool)}</div>
    ${a.what ? `<pre><code>${esc(a.what)}</code></pre>` : ''}
    <div class="inline">${b('always', 'Always accept', 'yes')}${b('session', 'Accept for this session', 'yes')}${b('once', 'Accept once', 'yes')}${b('deny', 'Don\'t accept')}${b('never', 'Never accept')}</div>
    <div class="note">"Always" and "Never" are saved for this workspace: change them in <a href="${base()}/admin/agents">${S.route.wid === 'zero' ? 'Settings' : 'Preferences'}, Agents</a>. "This session" lasts as long as this thread.${others ? ` "Always", "This session" and "Never" also answer the ${others === 1 ? 'other ' + esc(a.tool) + ' request' : others + ' other ' + esc(a.tool) + ' requests'} waiting here.` : ''}</div>${spoken}</div>`;
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-approve]');
  if (!b) return;
  b.closest('.approval').querySelectorAll('button').forEach((x) => { x.disabled = true; });
  guard(async () => {
    try { await api(`/ws/${S.route.wid}/threads/${S.route.arg}/approvals/${b.dataset.aid}`, 'POST', { answer: b.dataset.approve }); }
    finally { S.last = ''; await load(); await thread(false); }
  });
});
const PREF = { allow: 'Always accept', ask: 'Ask every time', deny: 'Never accept' };
/* What one tool does at the Tools slider's notch `mode`, and where its value comes from: the slider itself, Settings
   ("Same as everywhere") or saved for this workspace (an answer in a thread, or picked here). `levels` is the server's
   table of what each notch lets through by itself (permissions.LEVELS: level, folder, judge, ask); `own` the
   workspace's preferences, `g` the global ones (the same in Zero). `further`: an Always accept of the workspace's own
   that lets through what the notch would ask first. */
function toolSays(n, own, g, mode, levels, zero) {
  const L = levels || {}, at = L[mode] || L.default || { tools: {}, else: 'ask' };
  const lv = (at.tools || {})[n] || at.else || 'ask', name = (typeof MODE !== 'undefined' && MODE[mode] ? MODE[mode][0] : mode) || 'this level';
  const pref = own[n] || g[n] || '';
  const from = own[n] ? (zero ? 'Settings' : 'saved here') : g[n] ? 'Settings' : 'slider';
  const where = from === 'saved here' ? 'saved for this workspace' : from === 'Settings' ? 'same as everywhere' : 'from the slider';
  if (pref === 'deny') return { from, lv, further: false, text: `Never accept · ${where}` };
  if (lv === 'level') return { from: pref ? from : 'slider', lv, further: false, text: `Accepted by ${name}: it runs without asking at this level` };
  if (pref === 'allow') return { from, lv, further: from !== 'Settings' || !!zero, flagged: true, text: `Always accept · goes further than ${name} · ${where}` };
  const by = { folder: `${name} runs it inside the thread's folder and asks you elsewhere`, judge: `${name}'s judge passes routine calls and asks you for the rest`, ask: `${name} asks you every time` }[lv];
  return { from, lv, further: false, text: `${by} · ${where}` };
}
/* The workspace's own Always accept that go further than its notch: "Make them ask again" sets them back to ask. */
function toolsFurther(w, zero, mode) {
  const g = S.tools.global || {}, own = zero ? g : (w.tools || {});
  return Object.keys(own).filter((n) => toolSays(n, own, g, mode, S.tools.levels, zero).further);
}
/* One line per tool. With a workspace: its own preference, or the global one. Without: the global preferences. */
function toolPrefs(w) {
  const g = S.tools.global || {}, own = w ? (w.tools || {}) : g;
  const mode = (w && w.permission_mode) || S.settings.preferences.permission_mode;
  const names = [...new Set([...(S.tools.known || []), ...Object.keys(own)])];
  return `<div>${names.map((n) => { const say = toolSays(n, own, g, mode, S.tools.levels, !w);
    return `<div class="line"><span class="on">${esc(n)}</span><span class="mu toolsay ${say.flagged ? 'further' : ''}" data-from="${esc(say.from)}">${esc(say.text)}</span><span style="overflow:visible;flex-grow:2"><select class="field" data-tool="${esc(n)}" aria-label="${esc(n)}">
    ${w ? `<option value="">Same as everywhere: ${PREF[g[n] || 'ask'].toLowerCase()}</option>` : ''}
    ${Object.keys(PREF).map((p) => `<option value="${p}" ${(own[n] || (w ? '' : 'ask')) === p ? 'selected' : ''}>${PREF[p]}</option>`).join('')}</select></span></div>`; }).join('')}</div>`;
}
document.addEventListener('change', (e) => {
  const s = e.target.closest('select[data-tool]');
  if (!s) return;
  const everywhere = S.route.wid === 'zero';   /* Zero's tool preferences are the global ones */
  guard(async () => {
    await api(everywhere ? '/tools' : `/ws/${S.route.wid}/tools`, 'PUT', { tool: s.dataset.tool, pref: s.value || null });
    await load();
    if (S.route.page === 'wsadmin') wsAdmin();
  });
});
