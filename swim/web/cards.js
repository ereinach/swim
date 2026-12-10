'use strict';
/* Cards of a reply (swim/cards.py), beside blocks.js's: an event to put on the calendar and a person to put in
   People, both edited in place and applied with a click; a comparison to sort and pick from; a text revised, change
   by change, each accepted or turned down. The last two are answered as a message, as a tradeoff is. */
const cardKey = (t, m, kind, k) => `card:${t.id}:${m.id}:${kind}:${k}`;
const cardEdit = (key) => JSON.parse(localStorage.getItem(key) || 'null');
const cardOwner = (el) => { const b = el.closest('[data-card]'), t = S.thread; return b && t && { b, t, m: t.messages.find((x) => `${t.id}:${x.id}` === b.dataset.block) }; };
const cardRow = (f, label, value, off, type = 'text') => `<label class="emrow"><span>${label}</span><input type="${type}" data-cf="${f}" value="${esc(value || '')}" ${off}></label>`;

/* --------------------------------------------------------------- event */
function eventCard(t, m, e, k) {
  const key = cardKey(t, m, 'event', k), ed = e.done ? null : cardEdit(key), v = (f) => (ed && ed[f] != null ? ed[f] : e[f] || '');
  const [d, s] = String(v('start')).split('T'), end = String(v('end')).split('T')[1] || '', off = e.done ? 'disabled' : '';
  const alerts = [['', 'No alert'], ['0', 'At the start'], ['10', '10 minutes before'], ['30', '30 minutes before'], ['60', 'An hour before'], ['1440', 'A day before']];
  const a = ed ? String(ed.alert ?? '') : String(e.alert || '30');   /* half an hour before, unless the agent says otherwise */
  return `<div class="block card event ${e.done ? 'asked' : ''}" data-card="event" data-item="${k}" data-ckey="${esc(key)}" data-block="${esc(bkey(t, m))}" role="group" aria-label="An event to put on the calendar">
    <div class="lab">Event${ed ? ' · edited' : ''}</div>
    ${cardRow('title', 'What', v('title'), off)}
    <div class="emrow two"><span>When</span><input type="date" data-cf="date" value="${esc(d || '')}" ${off}><input type="time" data-cf="time" value="${esc((s || '').slice(0, 5))}" ${off}><em>to</em><input type="time" data-cf="endtime" value="${esc(end.slice(0, 5))}" ${off}></div>
    ${cardRow('where', 'Where', v('where'), off)}${cardRow('guests', 'With', v('guests'), off)}
    <label class="emrow"><span>Alert</span><select data-cf="alert" ${off}>${alerts.map(([x, l]) => `<option value="${x}" ${x === a || (!alerts.some((y) => y[0] === a) && x === '30') ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
    <textarea data-cf="note" rows="2" placeholder="A note" ${off}>${esc(v('note'))}</textarea>
    <div class="inline">${e.done ? `<span class="mu">${e.done === 'google' ? `On Google Calendar since ${esc(when(e.at, true))}.${e.link ? ` <a href="${esc(e.link)}" target="_blank" rel="noopener">Open it</a>` : ''}` : `On the calendar since ${esc(when(e.at, true))}.`}</span>` : `<button type="button" class="pill yes" data-cardgo="add">${e.google ? 'Add to Google Calendar' : 'Add to the calendar'}</button>`}<span class="mu cstate">${esc(e.error || '')}</span></div></div>`;
}
const eventFields = (b) => {
  const f = Object.fromEntries([...b.querySelectorAll('[data-cf]')].map((x) => [x.dataset.cf, x.value]));
  return { title: f.title, start: f.date + (f.time ? 'T' + f.time : ''), end: f.endtime && f.date ? `${f.date}T${f.endtime}` : '', where: f.where, guests: f.guests, alert: f.alert, note: f.note };
};

/* --------------------------------------------------------------- person */
function contactCard(t, m, c, k) {
  const sub = [c.role, c.company].filter(Boolean).join(' · ');
  const known = (c.known || []).filter((p) => p.id);
  const acts = c.done ? `<span class="mu">In People: <a href="${base()}/people/${esc(c.id)}">${esc(c.name)}</a>.</span>`
    : known.length ? `<span class="mu">People may have them already:</span>${known.map((p) => `<button type="button" class="pill yes" data-cardgo="link" data-person="${esc(p.id)}">Link ${esc(p.name)}${p.company ? ` (${esc(p.company)})` : ''}</button>`).join('')}<button type="button" class="pill" data-cardgo="new">Add as someone new</button>`
      : '<button type="button" class="pill yes" data-cardgo="add">Add to People</button>';
  return `<div class="block card contact ${c.done ? 'asked' : ''}" data-card="person" data-item="${k}" data-block="${esc(bkey(t, m))}" role="group" aria-label="A person to put in People">
    <div class="who2">${Life.face(c.name, { size: 36 })}<div><div class="q">${esc(c.name)}</div>${sub ? `<div class="mu">${esc(sub)}</div>` : ''}</div></div>
    ${c.emails || c.linkedin ? `<div class="links">${c.emails ? `<span>${esc(c.emails)}</span>` : ''}${c.linkedin ? `<a href="${esc(c.linkedin)}" target="_blank" rel="noopener">LinkedIn</a>` : ''}</div>` : ''}
    ${c.note ? `<div class="details">${md(c.note)}</div>` : ''}
    <div class="inline">${acts}<span class="mu cstate">${esc(c.error || '')}</span></div></div>`;
}

/* -------------------------------------------------------------- compare */
/* Drawn as an A2UI surface, sorted and picked from there (`SURFACE_OF.compare` in a2ui.js); once answered it stays, and
   answers nothing. */
function compareCard(t, m, i) {
  const on = live(t, i), r = !on && reply(t, i);
  const chosen = r && r.text.startsWith(CHOSE) ? r.text.slice(CHOSE.length).split('**')[0] : '';
  return surfaceSlot(t, m, 'compare', i, { cls: 'compare', after: on ? '' : `<div class="mu">${chosen ? `You chose ${esc(chosen)}.` : r ? 'You answered below.' : 'Not answered.'}</div>` });
}

/* --------------------------------------------------------------- revise */
const REV = {};   /* each revision's choices: change number -> true (accepted) or false (turned down) */
function reviseCard(t, m, i) {
  const c = m.revise, on = live(t, i), key = bkey(t, m), picks = REV[key] || {};
  let n = 0;
  const parts = c.parts.map((p) => {
    if (p.same != null) return `<div class="same">${esc(p.same)}</div>`;
    const k = n++, pick = picks[k];
    return `<div class="change ${pick === true ? 'ok' : pick === false ? 'no' : ''}">
      ${p.before ? `<div class="before">${esc(p.before)}</div>` : ''}${p.after ? `<div class="after">${esc(p.after)}</div>` : ''}
      ${on ? `<div class="inline"><button type="button" class="pill ${pick === true ? 'yes' : ''}" data-rpick="${k}" data-rdo="1">Accept</button><button type="button" class="pill ${pick === false ? 'yes' : ''}" data-rpick="${k}" data-rdo="0">Turn down</button></div>` : ''}</div>`;
  }).join('');
  const done = Object.keys(picks).length;
  return `<div class="block card revise ${on ? '' : 'asked'}" data-card="revise" data-block="${esc(key)}" role="group" aria-label="A text revised, change by change">
    <div class="lab">${esc(c.title || 'Changes')} · ${n} change${n === 1 ? '' : 's'}</div><div class="text">${parts}</div>
    ${on ? `<div class="inline"><button type="button" class="pill" data-rall>Accept all</button><button type="button" class="pill yes" data-rsend ${done < n ? 'disabled' : ''}>Send my choices</button><span class="mu">${done} of ${n} decided</span></div>`
      : `<div class="mu">${reply(t, i) ? 'You answered below.' : 'Not answered.'}</div>`}</div>`;
}
function reviseAnswer(c, picks) {
  let n = 0;
  const lines = c.parts.filter((p) => p.same == null).map((p) => {
    const k = n++, short = (s) => { const x = String(s || '').replace(/\s+/g, ' ').trim(); return x.length > 90 ? x.slice(0, 88) + '…' : x || '(nothing)'; };
    return `- Change ${k + 1}, ${picks[k] ? 'accepted' : 'turned down'}: «${short(p.before)}» → «${short(p.after)}»`;
  });
  const yes = Object.values(picks).filter(Boolean).length;
  return `On ${c.title || 'the text'}: ${yes} of ${n} changes accepted. Apply the accepted ones only.\n${lines.join('\n')}`;
}

/* --------------------------------------------------------------- clicks */
function cardRedraw(o) {
  const i = o.t.messages.indexOf(o.m), kind = o.b.dataset.card;
  if (kind === 'revise') o.b.outerHTML = reviseCard(o.t, o.m, i);
}
document.addEventListener('input', (e) => {
  const b = e.target.closest('.block.card.event');
  if (b && e.target.matches('[data-cf]')) {
    localStorage.setItem(b.dataset.ckey, JSON.stringify(eventFields(b)));
    const lab = b.querySelector('.lab'); if (!lab.textContent.includes('edited')) lab.textContent = 'Event · edited';
  }
});
document.addEventListener('click', (e) => {
  const x = e.target.closest('[data-cardgo], [data-rpick], [data-rall], [data-rsend]');
  if (!x || x.disabled) return;
  const o = cardOwner(x);
  if (!o || !o.m) return;
  const key = o.b.dataset.block;
  if (x.matches('[data-rpick]')) { REV[key] = { ...(REV[key] || {}), [x.dataset.rpick]: x.dataset.rdo === '1' }; return cardRedraw(o); }
  if (x.matches('[data-rall]')) { const n = o.m.revise.parts.filter((p) => p.same == null).length; REV[key] = Object.fromEntries([...Array(n).keys()].map((k) => [k, true])); return cardRedraw(o); }
  if (x.matches('[data-rsend]')) return guard(() => answer(reviseAnswer(o.m.revise, REV[key] || {}), x));
  /* an event or a person, applied */
  const kind = o.b.dataset.card, fields = kind === 'event' ? eventFields(o.b) : {};
  guard(async () => {
    o.b.querySelectorAll('button, input, select, textarea').forEach((y) => { y.disabled = true; });
    try {
      await api(bpath() + '/cards', 'POST', { message: o.m.id, kind, item: +o.b.dataset.item, do: x.dataset.cardgo, person: x.dataset.person || '', fields });
      if (o.b.dataset.ckey) localStorage.removeItem(o.b.dataset.ckey);
    } finally {
      S.last = ''; await thread(false);
      if (o.b.isConnected) o.b.querySelectorAll('button, input, select, textarea').forEach((y) => { y.disabled = false; });
    }
  });
});
