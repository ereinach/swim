/* The phone's browser page (#/w/<wid>/browser): the workspace's browser as a picture that refreshes, tapped to click,
   with a box to type in, scroll and back, and under it what was lately done there, by an agent or by the owner.
   It asks the same pilot the agents use (POST /api/ws/<id>/browser, swim/pilot.py): the desktop app's pane while its
   window is open, else the server's own browser. */
let MB = { timer: 0, busy: false, again: false, pending: 0 };

const mbIcon = (d, w = 1.7) => `<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const MB_ICON = {
  globe: M_ICON.globe,
  lock: mbIcon('<rect x="5.5" y="11" width="13" height="9" rx="2.2"/><path d="M8.5 11V8.2a3.5 3.5 0 0 1 7 0V11"/>'),
  go: mbIcon('<path d="M5 12h14M13 6l6 6-6 6"/>', 1.8),
  back: mbIcon('<path d="M15 5l-7 7 7 7"/>', 1.8),
  refresh: mbIcon('<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.5 4.5v4.2h-4.2"/>'),
  up: mbIcon('<path d="M12 19V5M6 11l6-6 6 6"/>'),
  down: mbIcon('<path d="M12 5v14M6 13l6 6 6-6"/>'),
  enter: mbIcon('<path d="M19 6v6a2 2 0 0 1-2 2H6"/><path d="M10 10l-4 4 4 4"/>'),
};
/* What a line of the activity did, in words (pilot.DOES). */
const MB_DID = { open: 'Opened', read: 'Read', click: 'Clicked', fill: 'Filled', select: 'Picked', check: 'Ticked', press: 'Pressed',
  back: 'Went back', tap: 'Tapped', type: 'Typed', scroll: 'Scrolled' };
const MB_LIVE = 10;   /* an agent's action this many seconds ago or less: it is at work in the browser */

function mBrowser() {
  const wid = S.route.wid, w = wsOf(wid);
  theme(null);
  head(`<a class="icon" href="#/w/${esc(wid)}" aria-label="Back to the threads">${ICON.back}</a>`, 'Browser', '', w ? `${esc(w.num)} ${esc(w.name)}` : '');
  $('#main').innerHTML = `<div class="mbr busy">
    <div class="mbtop">
      <form id="mbgo" class="mbaddr">
        <span id="mbsite" class="mbsite">${MB_ICON.globe}</span>
        <input id="mburl" type="url" inputmode="url" enterkeyhint="go" placeholder="Type an address" aria-label="Address" autocapitalize="off" autocorrect="off" spellcheck="false">
        <button class="mbgo" aria-label="Go">${MB_ICON.go}</button>
      </form>
      <div class="mbbar">
        <button data-do="back" aria-label="Back" title="Back">${MB_ICON.back}</button>
        <button data-do="refresh" aria-label="Refresh" title="Refresh">${MB_ICON.refresh}</button>
        <span id="mbtitle" class="mbtitle"></span>
        <button data-scroll="-1" aria-label="Scroll up" title="Scroll up">${MB_ICON.up}</button>
        <button data-scroll="1" aria-label="Scroll down" title="Scroll down">${MB_ICON.down}</button>
      </div>
    </div>
    <div class="mbscroll">
      <p id="mberr" class="mberr" role="status" hidden></p>
      <div id="mbshot" class="shot loading">
        <img id="mbimg" alt="The page in the browser: tap it to click" hidden>
        <div id="mbmsg" class="mbstate" hidden></div>
        <i class="mbprog" aria-hidden="true"></i>
      </div>
      <div class="msec">Activity<span id="mbwork" class="mbwork" hidden><i></i>Agent is working</span></div>
      <ol id="mbact" class="act"></ol>
    </div>
    <form id="mbtype" class="mbkeys">
      <div class="mrow">
        <input id="mbtext" placeholder="Type into the field you tapped" aria-label="Text to type" enterkeyhint="send" autocapitalize="off" autocomplete="off">
        <button type="button" class="mbtn" data-key="Enter" aria-label="Press Enter" title="Press Enter">${MB_ICON.enter}</button>
        <button class="msend" aria-label="Type it" title="Type it">${MB_ICON.up}</button>
      </div>
    </form></div>`;
  const go = (cmd) => {
    mbNote(''); mbBusy(1);
    return api(`/ws/${wid}/browser`, 'POST', cmd).catch((e) => ({ error: e.message })).then((got) => { mbBusy(-1); if (got.error) mbNote(got.error); return mbLook(wid); });
  };
  $('#mbgo').onsubmit = (e) => { e.preventDefault(); let u = $('#mburl').value.trim(); if (u && !/^https?:\/\//i.test(u)) u = 'https://' + u; if (u) { $('#mburl').blur(); go({ do: 'open', url: u }); } };
  $('#mburl').onfocus = (e) => e.target.select();
  $('#mbtype').onsubmit = (e) => { e.preventDefault(); const t = $('#mbtext').value; if (t) { $('#mbtext').value = ''; go({ do: 'type', text: t }); } };
  $('.mbr').onclick = (e) => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.do === 'back') go({ do: 'back' });
    else if (b.dataset.do === 'refresh') { mbBusy(1); mbLook(wid).finally(() => mbBusy(-1)); }
    else if (b.dataset.scroll) go({ do: 'scroll', dy: Number(b.dataset.scroll) * 500 });
    else if (b.dataset.key) go({ do: 'press', key: b.dataset.key, sure: true });
  };
  $('#mbimg').onclick = (e) => {
    const r = e.target.getBoundingClientRect();
    mbTapped(e.clientX - r.left, e.clientY - r.top);
    go({ do: 'tap', x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height });
  };
  MB.pending = 1;   /* the first look */
  clearInterval(MB.timer);
  MB.timer = setInterval(() => { if (S.route.page !== 'browser') return clearInterval(MB.timer); mbLook(wid); }, 3000);
  mbLook(wid).finally(() => mbBusy(-1));
}

/* Something asked of the browser is under way (or done): the bar over the picture runs while any is. */
function mbBusy(by) {
  MB.pending = Math.max(0, MB.pending + by);
  $('.mbr')?.classList.toggle('busy', MB.pending > 0);
}
/* Why the last thing asked did not go, above the picture until the next one. */
function mbNote(text) {
  const el = $('#mberr'); if (!el) return;
  el.hidden = !text;
  el.innerHTML = text ? `${ICON.warn}<span>${esc(text)}</span>` : '';
}
/* Where the owner tapped: a dot that spreads and fades, over the picture. */
function mbTapped(x, y) {
  const dot = document.createElement('span');
  dot.className = 'mbtap'; dot.style.left = x + 'px'; dot.style.top = y + 'px';
  $('#mbshot').append(dot);
  setTimeout(() => dot.remove(), 700);
}
/* One line of the activity: who, what they did and to what, when. */
function mbLine(l) {
  const agent = l.who === 'agent';
  return `<li class="${agent ? 'agent' : 'you'}"><span class="who">${agent ? 'Agent' : 'You'}</span>
    <span class="what"><b>${esc(MB_DID[l.do] || l.do)}</b>${l.what ? ` ${esc(l.what)}` : ''}${l.error ? `<small>${esc(l.error)}</small>` : ''}</span>
    <time class="cond">${when(new Date(l.at * 1000).toISOString())}</time></li>`;
}

async function mbLook(wid) {
  if (MB.busy) { MB.again = true; return; }   /* asked while one is on its way: one more look after it */
  MB.busy = true;
  try {
    const [v, a] = await Promise.all([
      api(`/ws/${wid}/browser`, 'POST', { do: 'view' }).catch((e) => ({ error: e.message })),
      api(`/ws/${wid}/browser/activity`).catch(() => ({ activity: [] }))]);
    if (S.route.page !== 'browser' || !$('#mbimg')) return;
    const img = $('#mbimg'), msg = $('#mbmsg'), shot = $('#mbshot');
    shot.classList.remove('loading');
    if (v.image) {
      if (v.width && v.height) img.style.aspectRatio = `${v.width} / ${v.height}`;
      img.src = 'data:image/jpeg;base64,' + v.image; img.hidden = false; msg.hidden = true;
      if (document.activeElement !== $('#mburl')) $('#mburl').value = v.url || '';
      $('#mbsite').innerHTML = /^https:/i.test(v.url || '') ? MB_ICON.lock : MB_ICON.globe;
      $('#mbtitle').textContent = v.title || '';
    } else {
      img.hidden = true; msg.hidden = false;
      $('#mbtitle').textContent = '';
      $('#mbsite').innerHTML = MB_ICON.globe;
      msg.className = 'mbstate' + (v.error ? ' bad' : '');
      msg.innerHTML = v.error
        ? `${ICON.warn}<b>The browser did not answer</b><span>${esc(v.error)}</span>`
        : `${MB_ICON.globe}<b>Nothing is open yet</b><span>Type an address above to open a page in this workspace's browser.</span>`;
    }
    const lines = (a.activity || []).slice().reverse().slice(0, 12), now = Date.now() / 1000;
    const live = lines.some((l) => l.who === 'agent' && now - l.at <= MB_LIVE);
    $('#mbwork').hidden = !live;
    shot.classList.toggle('live', live);
    const html = lines.map(mbLine).join('') || '<li class="none">Nothing done here yet. What you and the agents do in this browser shows here.</li>';
    if ($('#mbact').dataset.html !== html) { $('#mbact').innerHTML = html; $('#mbact').dataset.html = html; }
  } finally {
    MB.busy = false;
    if (MB.again) { MB.again = false; if (S.route.page === 'browser') mbLook(wid); }
  }
}
