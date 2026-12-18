/* The browser's panes, and where each belongs. A pane is one live page of the projector's browser: a tab. Each place has
   its own: a thread (`<workspace>/t/<thread>`, as the web app names a place: projPlace in web/projector.js), or a workspace
   outside its threads (`<workspace>`: its home, its inbox). A place's first tab is named as the place; each further tab
   adds its id (`<place>#<tab>`: one the owner opened, `b:…`, or a site a reply projected, `p:…`). An agent acts in its
   thread's first tab. All the panes of a workspace share its profile, so a sign-in made in one holds in the others; only
   the page differs. Pure: main.js keeps the views, this file the names. */
'use strict';

const key = (wid, tid, tab) => (wid || 'zero') + (tid ? '/t/' + tid : '') + (tab ? '#' + tab : '');
const placeOfKey = (k) => String(k || '').split('#')[0];   /* a pane's place, whichever tab it is */
const tabOf = (k) => { const s = String(k || ''), i = s.indexOf('#'); return i < 0 ? '' : s.slice(i + 1); };
const widOf = (k) => placeOfKey(k).split('/')[0] || 'zero';
const tidOf = (k) => { const p = placeOfKey(k).split('/'); return p[1] === 't' && p[2] ? p[2] : ''; };

/* The place a Swim window's page is at, from its address (`#/w/<id>/t/<thread>`; a page outside a thread is its
   workspace's, any other Zero's). A project's thread read from Zero (`#/w/zero/t/<project>/<thread>`, web/across.js) is
   the same place as in its project. */
function placeOf(url) {
  const hash = String(url || '').split('#')[1] || '';
  let p;
  try { p = hash.replace(/^\/?/, '').split('?')[0].split('/').map(decodeURIComponent); } catch { return 'zero'; }
  const wid = p[0] === 'w' && p[1] ? p[1] : 'zero';
  if (wid === 'zero' && p[2] === 't' && p[4]) return key(p[3], p[4]);
  return key(wid, p[2] === 't' ? p[3] : '');
}

/* The pane a command of the bar is for (reload, back, the console…): the one it names, when it names one (none there:
   nothing, never another's); else the one on screen, never one put away. `views`: key -> pane. */
const aim = (views, named, onScreen) => (named ? views.get(named) : onScreen) || null;

module.exports = { key, widOf, tidOf, tabOf, placeOfKey, placeOf, aim };
