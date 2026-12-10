'use strict';

/* The connections a service refuses (health.py), on one line above a workspace's pages: each with its logo and what
   the service said. And the server that ran out of memory (its command in the tooltip), with Dismiss in place of Fix. A click goes where it is fixed: Settings for what is connected once, the workspace's Preferences
   for a sign-in of its own. A network that is down is not said here: it is not the connection. */
const HEALTH = { wid: '', at: 0, html: '' };
const HEALTH_EVERY = 20000;
async function healthLine(now) {
  const el = $('#health'), wid = S.route.wid;
  if (!wid || S.route.page === 'wsadmin') { el.hidden = true; HEALTH.wid = ''; return; }
  if (!now && HEALTH.wid === wid && Date.now() - HEALTH.at < HEALTH_EVERY) return;
  HEALTH.wid = wid; HEALTH.at = Date.now();
  let got;
  try { got = await api(`/ws/${wid}/health`); } catch { return; }
  const tip = (p) => p.fix === 'dismiss' ? `${p.detail || ''}\n\nDismiss: said again at the next one` : p.fix === 'settings' ? 'Fix it in Settings, under Apps' : p.fix === 'browser' ? 'Sign in again in this workspace\'s browser' : 'Fix it in this workspace\'s Preferences';
  const html = got.problems.map((p) => `<button type="button" class="healthfix" data-fix="${p.fix}"${p.reconnect ? ` data-account="${esc(p.account)}"` : ''} data-name="${esc(p.name || '')}" title="${esc(tip(p))}">${appIcon(p.app, appName(p.app))}<b>${esc(appName(p.app))}${p.name && p.name !== appName(p.app) ? ` · ${esc(p.name)}` : ''}</b><span>${esc(p.error)}</span><span class="go">${p.fix === 'dismiss' ? 'Dismiss' : 'Fix'}</span></button>`).join('');
  if (html === HEALTH.html && !el.hidden === !!html) return;
  HEALTH.html = html; el.innerHTML = html; el.hidden = !html;
  el.querySelectorAll('[data-fix]').forEach((b) => { b.onclick = () => {
    if (b.dataset.fix === 'dismiss') return guard(async () => { await api(`/ws/${wid}/health/memory/seen`, 'POST'); healthLine(true); });   /* the server ran out of memory (health.memory): read, put away */
    if (b.dataset.account) return guard(async () => {   /* a Composio account: its sign-in page opens right here, no hunting in Settings */
      const { url } = await api(`/accounts/${b.dataset.account}/refresh`, 'POST');
      if (url) { outside(url); afterSignIn(() => healthLine(true)); } else healthLine(true);
    });
    if (b.dataset.fix === 'browser' && DESK) return openBrowser('https://' + b.dataset.name);   /* a shared site the server could not get into (lock.js) */
    if (b.dataset.fix === 'browser') { S.focus = 'wsignins'; return go(`#/w/${wid}/admin/access`); }
    S.focus = b.dataset.fix === 'settings' ? 'apps' : 'wsessions';
    go(b.dataset.fix === 'settings' ? settingsTab('access') : `#/w/${wid}/admin/access`);   /* prefs.js: Apps are under Access */
  }; });
}
/* After a page is drawn, or a section of it that comes later: the section a click on the line asked for. */
function healthFocus() {
  const at = S.focus && document.getElementById(S.focus);
  if (!at) { S.focus = ''; return; }
  if (at.hidden) return;   /* filled a moment later (sessions.js), which calls again */
  S.focus = '';
  at.scrollIntoView({ block: 'start' });
}
