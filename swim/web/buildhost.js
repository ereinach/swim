'use strict';
/* The build machine of a workspace (swim/buildhost.py), in its Preferences under Access: another computer of the
   owner's where its agents build and run what the server cannot (a macOS app). Its address, the commands allowed
   without asking, the line to paste there once, and a check. */
async function buildhostPrefs(wid) {
  const first = document.querySelector('#main #apps');
  if (!first) return;
  let box = document.querySelector('#wbuild');
  if (!box) { box = document.createElement('section'); box.className = 'stack'; box.id = 'wbuild'; first.parentNode.appendChild(box); }
  const m = await api(`/ws/${wid}/buildhost`);
  const allow = (m.allow.length ? m.allow : m.host ? [] : m.suggested).join('\n');
  box.innerHTML = `<h2>Build machine</h2>
    <div class="note">Another computer of yours where the agents here build and run what this one cannot, such as a macOS app. Swim copies a thread's folder there, into <code>~/swim-builds/</code>, and runs one command in it. The app it builds opens on that computer's screen.</div>
    <div class="inline"><input id="bhuser" placeholder="user on that computer" value="${esc(m.user)}" style="max-width:14em"><span class="mu">@</span><input id="bhhost" placeholder="its name or address, such as my-mac" value="${esc(m.host)}" style="max-width:20em"></div>
    <label class="stack"><span class="mu">Commands that run without asking, one a line (a command starts with one of them). Any other waits for your answer in the thread.</span>
      <textarea id="bhallow" rows="6" spellcheck="false">${esc(allow)}</textarea></label>
    <div class="inline"><button class="pill" id="bhsave">Save</button><button class="pill" id="bhcheck">Check</button><button class="pill" id="bhclean">Clean up now</button><span class="note" id="bhsays"></span></div>
    <div class="note">What the builds leave there is removed by itself each night: a thread's folder once the thread is archived, or after ${m.idle} days with no build, with what Xcode kept of it (DerivedData).</div>
    <details><summary>Set up that computer, once</summary>
      <div class="note">1. On a Mac, turn on Remote Login: System Settings, General, Sharing. 2. Paste this line in a terminal there. It lets Swim's key do one thing: copy into <code>~/swim-builds/</code> and run a command from a thread's folder there. Each one is written to <code>~/.swim-build/log</code>.</div>
      <textarea id="bhinstall" rows="4" readonly spellcheck="false">${esc(m.install)}</textarea>
      <div class="inline"><button class="pill" id="bhcopy">Copy</button></div></details>`;
  const says = (text) => { $('#bhsays').textContent = text; };
  const save = () => api(`/ws/${wid}/buildhost`, 'PUT', { host: $('#bhhost').value, user: $('#bhuser').value, allow: $('#bhallow').value });
  $('#bhsave').onclick = () => guard(async () => { await save(); says('Saved. It applies from the agents\' next turn.'); });
  $('#bhcheck').onclick = () => guard(async () => {
    await save(); says('Checking…');
    const r = await api(`/ws/${wid}/buildhost/check`, 'POST');
    says(r.ok ? `It answers: ${r.says}.` : `Not yet: ${r.says}`);
  });
  $('#bhclean').onclick = () => guard(async () => {
    says('Cleaning up…');
    const r = await api(`/ws/${wid}/buildhost/clean`, 'POST');
    if (r.error) return says(r.error);
    const mb = Math.round(r.freed / 1024);
    says(r.dropped.length ? `Removed ${r.dropped.length} folder${r.dropped.length > 1 ? 's' : ''}, ${mb} MB freed; ${r.kept} kept.` : `Nothing to remove; ${r.kept} kept.`);
  });
  $('#bhcopy').onclick = () => { navigator.clipboard.writeText($('#bhinstall').value); $('#bhcopy').textContent = 'Copied'; };
}
