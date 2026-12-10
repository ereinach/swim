/* The guardian (swim/guardian.py): one per workspace, off until turned on in its Preferences. When the owner
   stays past the time they allow themselves here, or comes outside the days and hours they keep for it, it
   steps in: why they turned it on, what they did today, a nudge to go. Two ways out, no close button: "I'm
   stopping", or "Not yet", which asks what has to be done before they leave. It looks on the screen ping
   (dashboard.js), once a minute, and after each message sent (dock.js). */

const GD = { open: '' };   /* the workspace whose guardian is on screen */

function guardianShow(wid, g) {
  if (!g || GD.open || wid !== S.route.wid) return;
  GD.open = wid;
  const w = S.workspaces.find((x) => x.id === wid) || {}, d = g.today;
  const agents = d.agent_minutes >= 60 ? `${Math.floor(d.agent_minutes / 60)} h ${String(d.agent_minutes % 60).padStart(2, '0')}` : `${d.agent_minutes} min`;
  const facts = [`${d.messages} message${d.messages === 1 ? '' : 's'} sent`, `${d.threads} thread${d.threads === 1 ? '' : 's'} moved`, d.agent_minutes ? `agents at work for ${agents}` : ''].filter(Boolean).join(' · ');
  const box = document.createElement('div');
  box.id = 'guardian';
  box.innerHTML = `<div class="mailsheet small gsheet" role="dialog" aria-modal="true" aria-labelledby="gtitle">
    <div class="mu cond">Guardian · ${esc(w.num || '')} ${esc(w.name || '')}</div>
    <h2 id="gtitle">${g.promise ? 'Is it done?' : 'You have done a lot today.'}</h2>
    ${g.promise ? `<div class="gpromise"><div>${esc(g.promise.text)}</div>${g.promise.leave_when ? `<blockquote>${esc(g.promise.leave_when)}</blockquote>` : ''}</div>` : ''}
    <div class="stack" style="gap:6px">${g.reasons.map((r) => `<div>${esc(r)}</div>`).join('')}<div class="mu">${esc(facts)}</div></div>
    <div><div class="mu cond">Why you turned me on</div><blockquote>${esc(g.why)}</blockquote></div>
    <div class="gnudge">${esc(g.nudge)}</div>
    <div class="inline"><button class="pill" id="gstop">I'm stopping</button><button id="gnot" aria-expanded="false">Not yet</button></div>
    <form class="stack" id="gsnooze" hidden style="gap:10px">
      <label class="mu cond" for="gleave">What has to be done before you leave? Be true to yourself: I will read it back to you.</label>
      <textarea class="field" id="gleave" rows="2" required>${esc((g.promise && g.promise.leave_when) || '')}</textarea>
      <div class="inline"><select class="field" id="gmin" aria-label="Snooze for" style="flex:0 1 220px">${g.minutes.map((m) => `<option value="${m}">${m} more minutes</option>`).join('')}</select><button class="outline">Snooze</button></div></form></div>`;
  document.body.appendChild(box);
  const done = () => { box.remove(); GD.open = ''; };
  $('#gstop').onclick = () => guard(async () => {
    await api(`/ws/${encodeURIComponent(wid)}/guardian/stop`, 'POST');
    done();
    if (wid !== 'zero') go('#/w/zero');
  });
  $('#gnot').onclick = () => { $('#gsnooze').hidden = false; $('#gnot').setAttribute('aria-expanded', 'true'); $('#gleave').focus(); };
  $('#gsnooze').onsubmit = (e) => { e.preventDefault(); guard(async () => {
    const leave_when = $('#gleave').value.trim();
    if (!leave_when) return $('#gleave').focus();
    await api(`/ws/${encodeURIComponent(wid)}/guardian/snooze`, 'POST', { minutes: +$('#gmin').value, leave_when });
    done();
  }); };
  $('#gstop').focus();
}

/* After a message is sent: the guardian looks at every turn, not only once a minute. */
function guardianLook(wid) {
  api(`/ws/${encodeURIComponent(wid)}/guardian`).then((r) => guardianShow(wid, r.guardian)).catch(() => {});
}

/* Its section in the workspace's Preferences. */
function guardianPrefs(w) {
  const g = { on: false, why: '', hours: null, days: [0, 1, 2, 3, 4, 5, 6], start: '', end: '', ...(w.guardian || {}) };
  const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d, i) => `<label class="gday"><input type="checkbox" data-gday value="${i}" ${g.days.includes(i) ? 'checked' : ''}>${d}</label>`).join('');
  return `<section class="stack" id="gprefs"><h2>When it steps in</h2><div>
      <label class="line check"><input class="fix" type="checkbox" id="gon" ${g.on ? 'checked' : ''}><span class="on">On</span><span class="mu" style="flex-grow:3">Steps in when you stay here longer than you meant to</span></label>
      <div class="line"><span class="on">Why</span><span style="overflow:visible;flex-grow:3"><input class="field" id="gwhy" aria-label="Why you turn the guardian on" placeholder="In your words, for the moment it steps in" value="${esc(g.why)}"></span></div>
      <div class="line"><span class="on">A day at most</span><span style="overflow:visible;flex-grow:3"><input class="field" id="ghours" type="number" min="0.5" max="24" step="0.5" aria-label="Hours a day at most" placeholder="Hours, or no limit" value="${g.hours ?? ''}" style="width:180px"></span></div>
      <div class="line"><span class="on">Days</span><span class="gdays" style="overflow:visible;flex-grow:3">${days}</span></div>
      <div class="line"><span class="on">Hours</span><span class="inline" style="overflow:visible;flex-grow:3"><input class="field" id="gstart" type="time" aria-label="From" value="${esc(g.start)}" style="flex:0 0 140px"><span class="mu">to</span><input class="field" id="gend" type="time" aria-label="To" value="${esc(g.end)}" style="flex:0 0 140px"></span></div></div>
      <div class="note">The guardian watches your own time here, not the agents'. It steps in after the hours a day you allow, or when you are here outside the days and hours you keep for this workspace, and reads you back why you turned it on. To snooze it, you say what has to be done before you leave: it quotes that back, and the agents here read it and help you get there. Leave a field empty for no limit.</div></section>`;
}

function guardianBind(save) {
  const read = () => ({
    on: $('#gon').checked, why: $('#gwhy').value.trim(), hours: $('#ghours').value === '' ? null : +$('#ghours').value,
    days: [...document.querySelectorAll('[data-gday]:checked')].map((x) => +x.value), start: $('#gstart').value, end: $('#gend').value,
  });
  const send = () => {
    const g = read();
    if (g.on && !g.why) { $('#gwhy').focus(); $('#gwhy').placeholder = 'Say why first: it reads it back to you when it steps in'; return; }
    if (!g.start !== !g.end) return;   /* wait for the other end of the hours */
    save({ guardian: g });
  };
  for (const el of document.querySelectorAll('#gprefs input')) el.onchange = send;
}
