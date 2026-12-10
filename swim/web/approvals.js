'use strict';

/* ------------------------------------------------- approvals and tool preferences
   When Main needs a tool that is not already accepted, its call waits and the thread
   shows these buttons. "Always" and "Never" are saved for the workspace; every tool's
   preference can be changed under Agents (this workspace) and Settings (everywhere). */
function approval(a, _, all = []) {
  const spoken = a.word ? `<div class="note">In the voice session, saying <b>${esc(a.word)}</b> accepts it once.</div>` : '';   /* voice.js */
  const others = all.filter((x) => x.tool === a.tool && x.id !== a.id).length;
  const b = (answer, label, cls = '') => `<button class="${cls}" data-approve="${answer}" data-aid="${esc(a.id)}">${label}</button>`;
  /* A call that cannot be taken back (Chaotic good, or deleting production data in Chaotic neutral) is accepted one at a time. */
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
/* One line per tool. With a workspace: its own preference, or the global one. Without: the global preferences. */
function toolPrefs(w) {
  const g = S.tools.global || {}, own = w ? (w.tools || {}) : g;
  const names = [...new Set([...(S.tools.known || []), ...Object.keys(own)])];
  return `<div>${names.map((n) => `<div class="line"><span class="on">${esc(n)}</span><span style="overflow:visible;flex-grow:2"><select class="field" data-tool="${esc(n)}" aria-label="${esc(n)}">
    ${w ? `<option value="">Same as everywhere: ${PREF[g[n] || 'ask'].toLowerCase()}</option>` : ''}
    ${Object.keys(PREF).map((p) => `<option value="${p}" ${(own[n] || (w ? '' : 'ask')) === p ? 'selected' : ''}>${PREF[p]}</option>`).join('')}</select></span></div>`).join('')}</div>`;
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
