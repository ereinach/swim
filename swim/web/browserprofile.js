'use strict';

/* The profile chip in the browser's bar: which of the workspace's profiles the browser shows, and a menu to show
   another (desktop/profiles.js). Swim's own holds the sign-ins made in the pane; each synced profile (Preferences →
   Access, swim/cookiesync.py) holds the cookies of one of the owner's own browser profiles, in a jar of its own, so two
   accounts of one site never mix. Switching reloads the page on the other profile; nothing is emptied.

   Hidden when the workspace ticks no profile (there is nothing to choose) or the desktop app is older than the menu.
   The menu is the desktop app's own: an HTML one would open under the pane, which is drawn above the page. */
function profileDraw(s) {
  const b = $('#browserprofile');
  if (!b) return;
  const can = !!(DESK && DESK.browser && DESK.browser.profiles) && !B.cur && !!s && s.profiles > 0;
  b.hidden = !can;
  if (!can) return;
  const p = s.profile;
  const name = p ? p.name : 'Swim';
  const tip = p ? `Signed in as ${p.name}${p.account && p.account !== p.name ? ' (' + p.account + ')' : ''}, from ${p.browser || 'your browser'}. Click to show another profile.`
    : 'The sign-ins made in Swim. Click to show one of your browser profiles.';
  b.className = p ? 'on' : '';
  b.innerHTML = `<span class="bpdot" aria-hidden="true">${esc((name.trim()[0] || '?').toUpperCase())}</span><span class="bpname">${esc(name)}</span>`;
  b.title = tip;
  b.setAttribute('aria-label', tip);
}
function profileBind() {
  const b = $('#browserprofile');
  if (b) b.onclick = () => DESK.browser.profiles(S.route.wid || 'zero');
}
