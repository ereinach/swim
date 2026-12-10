/* A code block in a message, with two buttons on its right: Copy puts its text on the clipboard; Play types it in the
   workspace's shell (the running shell of this thread, else any running shell of the workspace, else a new one) and opens
   it in the dock. Code in a language that is not a shell's has Copy only. md() (core.js) draws the block through codeBlock. */
'use strict';

const SHELL_LANGS = ['', 'sh', 'bash', 'zsh', 'shell', 'console', 'fish'];
const COPY_ICON = '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="5.5" y="5.5" width="8" height="8" rx="1.5"/><path d="M10.5 5.5V3.5a1 1 0 0 0-1-1h-6a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2"/></svg>';
const PLAY_ICON = '<svg aria-hidden="true" width="12" height="12" viewBox="0 0 9 10"><path d="M1 1v8l7-4z" fill="currentColor"/></svg>';

function codeBlock(lang, text) {
  const play = SHELL_LANGS.includes((lang || '').toLowerCase()) && text.trim();
  return `<div class="codeblock"><pre><code>${esc(text)}</code></pre><span class="codebtns">
    <button type="button" class="codebtn" data-codecopy title="Copy">${COPY_ICON}</button>${play ? `
    <button type="button" class="codebtn" data-codeplay title="Run in the workspace's shell">${PLAY_ICON}</button>` : ''}</span></div>`;
}

/* The shell to type in: this thread's, else the workspace's, else a new one. */
async function codeShell(wid) {
  const t = typeof here === 'function' ? here() : null;
  const shells = ((S.workspaces.find((x) => x.id === wid) || {}).terminals || []).filter((x) => x.shell && x.running);
  const mine = (t && shells.find((x) => x.thread === t.id)) || shells.find((x) => !x.thread) || shells[0];
  if (mine) return mine.id;
  return (await api(`/ws/${wid}/terminals`, 'POST', { shell: true, thread: t ? t.id : null })).id;
}

document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-codecopy], [data-codeplay]');
  if (!b) return;
  const text = b.closest('.codeblock').querySelector('code').textContent;
  const done = () => { b.classList.add('ok'); setTimeout(() => b.classList.remove('ok'), 1200); };
  if (b.matches('[data-codecopy]')) { navigator.clipboard.writeText(text).then(done); return; }
  const wid = S.route && S.route.wid;
  if (!wid) return;
  guard(async () => {
    b.disabled = true;
    try {
      const id = await codeShell(wid);
      await api(`/ws/${wid}/terminals/${id}/input`, 'POST', { data: text.replace(/\n+$/, '') + '\n' });
      done();
      if (typeof openTerm === 'function') { await load(); await openTerm(wid, id); }
    } finally { b.disabled = false; }
  });
});
