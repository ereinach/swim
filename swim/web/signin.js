'use strict';

/* --------------------------------------------------------------- sign-in
   Main runs as the claude command on this computer. When its login is refused,
   the thread and Settings offer to run `claude auth login` from here. */
function signin(where) {
  const a = S.auth || {}, inThread = where === 'thread';
  const away = S.host && !S.host.local;   /* the server is another machine: its browser is nobody's, the link is the way */
  if (a.status === 'waiting') return `<div class="signin" role="status">
      <div class="on">Finish signing in in your browser.</div>
      <div class="note">${away ? (a.url ? `Swim runs on another machine: <a href="${esc(a.url)}" target="_blank" rel="noopener">open the sign-in page</a> here, then paste the code it shows.` : 'Waiting for the sign-in page…')
        : `Swim opened the Claude sign-in page in this computer's browser.${a.url ? ` If you don't see it, <a href="${esc(a.url)}" target="_blank" rel="noopener">open the sign-in page</a>.` : ''}`}</div>
      ${a.needs_code ? `<form class="inline" data-auth-code><input class="field" name="code" placeholder="Paste the code from the sign-in page" aria-label="Sign-in code" required><button class="pill">Send code</button></form>` : ''}
      <div class="inline"><button data-auth="cancel">Cancel</button></div></div>`;
  if (a.status === 'checking') return `<div class="signin" role="status"><div class="on">Checking the login with a one-word test prompt.</div></div>`;
  if (a.status === 'ok') return `<div class="signin" role="status"><div class="on">Claude Code is signed in.</div>
      <div class="note">${inThread ? 'Your message is being sent again.' : `Checked ${a.checked ? when(a.checked, true) : ''}.`}</div>
      ${inThread ? '' : '<div class="inline"><button data-auth="check">Check again</button><button data-auth="login">Sign in with another account</button></div>'}</div>`;
  const why = a.status === 'error' ? `The check did not get an answer: ${esc(a.detail)}`
    : a.status === 'signed_out' ? (a.detail && !inThread ? `The saved login was refused: ${esc(a.detail)}` : 'The saved login was refused.')
    : 'Not checked yet.';
  return `<div class="signin">
      <div class="on">${a.status === 'unknown' || !a.status ? 'Claude Code sign-in' : 'Claude Code is not signed in on this computer.'}</div>
      <div class="note">${why} ${away ? 'Signing in gives a link to the Claude sign-in page, and a code to paste back (or run <code>claude setup-token</code> on the server, see private/docs/HOSTING.md).' : "Signing in opens the Claude sign-in page in this computer's browser."}${inThread ? ' When it works, your message is sent again.' : ''}</div>
      <div class="inline"><button class="pill" data-auth="login">Sign in to Claude</button>
        <button data-auth="check">${inThread ? 'I signed in from a terminal, check again' : 'Check the login'}</button>
        <button data-auth="console">Use an Anthropic Console account instead</button></div></div>`;
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-auth]');
  if (!b) return;
  const act = b.dataset.auth;
  const call = act === 'console' ? api('/auth/login', 'POST', { console: true })
    : act === 'login' ? api('/auth/login', 'POST', {}) : api(`/auth/${act}`, 'POST');
  b.disabled = true;
  guard(async () => { S.auth = await call; refreshSignin(); });
});
document.addEventListener('submit', (e) => {
  const f = e.target.closest('[data-auth-code]');
  if (!f) return;
  e.preventDefault();
  guard(async () => { S.auth = await api('/auth/code', 'POST', { text: f.code.value }); refreshSignin(); });
});
function refreshSignin() {
  if (S.route.page === 'thread') thread(false);
  const box = $('#auth');
  if (box) { const html = signin('admin'); if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; } }
}
