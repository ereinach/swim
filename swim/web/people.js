/* People: the owner's address book. It is kept once, in Zero, and every other workspace shows the
   people linked to it. A person's page holds what is known about them and a timeline of every
   interaction. Loaded before core.js, whose helpers ($, esc, api, go, base, guard, md) it uses when
   a page is drawn. */
'use strict';

const PP = { q: '', seq: 0, timer: 0, names: null, prefill: null, mail: [] };
const CADENCE = [[0, 'No reminder'], [14, 'Every 2 weeks'], [30, 'Every month'], [90, 'Every 3 months'], [180, 'Every 6 months'], [365, 'Every year']];
const CHANNELS = ['meeting', 'call', 'email', 'message', 'other'];
const SOURCES = { mac: 'Mac Contacts', linkedin: 'LinkedIn', vcard: 'a vCard file' };
const FACT = { name: 'Name', company: 'Company', role: 'Role', city: 'City', birthday: 'Birthday' };
const sourceName = (s) => SOURCES[s] || s;
const dayOf = (iso) => new Date(iso.length === 10 ? iso + 'T12:00' : iso);
const fullDay = (iso) => dayOf(iso).toLocaleDateString([], { day: 'numeric', month: 'short', year: 'numeric' });
const today = () => new Date().toLocaleDateString('en-CA');   /* YYYY-MM-DD, in local time */
function ago(iso) {
  const days = Math.round((new Date(new Date().toDateString()) - new Date(dayOf(iso).toDateString())) / 864e5);
  if (days <= 0) return 'today';
  if (days === 1) return 'yesterday';
  if (days < 14) return `${days} days ago`;
  if (days < 60) return `${Math.round(days / 7)} weeks ago`;
  if (days < 730) return `${Math.round(days / 30.4)} months ago`;
  return `${Math.round(days / 365)} years ago`;
}
function birthday(b) {
  const m = /^(\d{4}|-)-(\d{2})-(\d{2})$/.exec(b || '');
  if (!m) return b || '';
  return new Date(2000, +m[2] - 1, +m[3]).toLocaleDateString([], { day: 'numeric', month: 'long' }) + (m[1] === '-' ? '' : ' ' + m[1]);
}
const isDue = (p) => p.due_in != null && p.due_in <= 0;
const split = (text) => text.split(/[,\n]/).map((x) => x.trim()).filter(Boolean);

/* ------------------------------------------------------------------ list */
function personRows(rows) {
  return rows.map((p) => `<button class="row person" data-go="${base()}/people/${p.id}">
      <span class="from"><span class="nm">${esc(p.name)}</span></span>
      <span class="text"><span class="title">${esc([p.role, p.company].filter(Boolean).join(', '))}</span><span class="preview">${esc([p.city, ...p.tags].filter(Boolean).join(' · '))}</span></span>
      <span class="cond ${isDue(p) ? 'due' : ''}">${isDue(p) ? 'Time to get in touch' : ''}</span><span class="time cond">${p.last ? ago(p.last) : ''}</span></button>`).join('');
}
/* People the owner wrote to who are in no one's card yet (directory.py): a click opens the form, filled in. */
function mailRows(rows) {
  PP.mail = rows;
  return rows.map((m, n) => `<button class="row person" data-mail="${n}">
      <span class="from"><span class="nm">${esc(m.name)}</span></span>
      <span class="text"><span class="title">${esc(m.address)}</span><span class="preview">${m.conversations === 1 ? 'One conversation' : `${m.conversations} conversations`}</span></span>
      <span class="cond"></span><span class="time cond">${m.last ? ago(m.last) : ''}</span></button>`).join('');
}
function fromMail(m) { PP.prefill = { name: m.name, emails: [m.address] }; go(`${base()}/people/new`); }
async function people() {
  const arg = S.route.arg;
  if (arg === 'new') return personForm(null);
  if (arg === 'import') return peopleImport();
  if (arg === 'duplicates') return peopleDuplicates();
  if (arg) return person(arg);
  const zero = S.route.wid === 'zero';
  $('#main').innerHTML = `<div class="page" style="padding-left:10px">
    <div class="head" style="padding:0 14px 24px"><h1>People</h1>
      <div class="inline">${zero ? `<button data-go="${base()}/people/import">Import</button>` : ''}<button class="pill" data-go="${base()}/people/new" data-layer="ctrl" data-key="n">Add person</button></div></div>
    <div style="padding:0 14px 28px"><input class="field" id="pq" type="search" placeholder="Search names, companies, notes and what was said" aria-label="Search people" autocomplete="off" spellcheck="false"></div>
    <div id="list"></div></div>`;
  $('#pq').value = PP.q;
  $('#pq').oninput = () => { PP.q = $('#pq').value; clearTimeout(PP.timer); PP.timer = setTimeout(() => guard(peopleList), 160); };
  await peopleList();
}
async function peopleList() {
  const wid = S.route.wid, zero = wid === 'zero', q = PP.q.trim(), seq = ++PP.seq, enc = encodeURIComponent;
  const [mine, all, dups, sug] = await Promise.all([
    api(`/people?ws=${enc(wid)}&q=${enc(q)}`),
    q && !zero ? api(`/people?q=${enc(q)}&limit=30`) : null,   /* the rest of the address book, to link someone from it */
    zero && !q ? api('/people/duplicates') : [],
    api(`/people/suggest?ws=${enc(wid)}&q=${enc(q)}&limit=${q ? 12 : 5}`),   /* who the owner wrote to, not in People yet */
  ]);
  if (seq !== PP.seq || !$('#list') || S.route.page !== 'people') return;   /* a later search answered first */
  const section = (label, rows, hot) => (rows ? `<div class="section ${hot ? 'hot' : ''}"><div class="label">${label}</div>${rows}</div>` : '');
  const where = zero ? 'your address book' : esc(ws().name);
  let html = '';
  if (q) {
    const others = all ? all.people.filter((p) => !p.workspaces.includes(wid)) : [];
    html = section(zero ? 'Best matches' : `In ${where}`, personRows(mine.people))
      + section('Elsewhere in your address book', personRows(others))
      + section('You wrote to them', mailRows(sug.mail))
      || `<div class="empty"><span>Nobody matches. Try other words: a company, a city, something that was said.</span></div>`;
  } else if (!mine.total) {
    html = `<div class="empty"><span>${zero ? 'Nobody here yet. Add a person, import your contacts, or tell the agent about someone you talked with.'
      : `Nobody is linked to ${where} yet. Add someone, or search your address book and the people you wrote to.`}</span></div>`
      + section('You write to them often', mailRows(sug.mail));
  } else {
    const more = mine.total > mine.people.length ? `<div class="note" style="padding:14px">Showing the first ${mine.people.length} of ${mine.total}. Search to find the others.</div>` : '';
    html = section('Needs you', dups.length ? `<button class="row" data-go="${base()}/people/duplicates"><span class="text"><span class="title">${dups.length === 1 ? 'One person may be listed twice' : `${dups.length} people may be listed twice`}</span><span class="preview">Say whether they are the same person</span></span></button>` : '', true)
      + section('Time to get in touch', personRows(mine.people.filter(isDue)), true)
      + section(zero ? `Everyone · ${mine.total}` : `In ${where} · ${mine.total}`, personRows(mine.people) + more)
      + section('You write to them often', mailRows(sug.mail));
  }
  $('#list').innerHTML = html;
  $('#list').querySelectorAll('[data-mail]').forEach((b) => { b.onclick = () => fromMail(PP.mail[+b.dataset.mail]); });
}

/* ---------------------------------------------------------------- person */
async function person(pid) {
  const p = await api(`/people/${encodeURIComponent(pid)}`), wid = S.route.wid;
  const redraw = () => person(pid);
  const save = (body) => guard(async () => { await api(`/people/${pid}`, 'PATCH', body); await redraw(); });
  const link = (id, name) => `<a href="${base()}/people/${id}">${esc(name)}</a>`;
  const web = (u) => 'https://' + u.replace(/^[a-z]+:\/*/i, '');   /* only ever a web address, whatever was imported */
  const facts = [
    ['Email', p.emails.map((e) => `<a href="mailto:${esc(e)}">${esc(e)}</a>`).join('<br>')
      + (p.domains || []).map((d) => `<br><button class="fix adv" data-dropdomain="${esc(d.domain)}" title="Mail from ${esc(d.domain)} is then read as a stranger's: Zero can call it cold">Remove everyone at ${esc(d.domain)}${d.people > 1 ? ` (${d.people})` : ''}</button>`).join('')],
    ['Phone', p.phones.map((t) => `<a href="tel:${esc(t.replace(/[^\d+]/g, ''))}">${esc(t)}</a>`).join('<br>')],
    ['Links', p.links.map((u) => `<a href="${esc(web(u))}" target="_blank" rel="noopener">${esc(u.replace(/^https?:\/\/(www\.)?/i, ''))}</a>`).join('<br>')],
    ['City', esc(p.city)], ['Birthday', esc(birthday(p.birthday))], ['Tags', esc(p.tags.join(' · '))],
  ].filter((f) => f[1]);
  const sub = [p.role, p.company].filter(Boolean).join(', ');
  const cadence = CADENCE.some(([d]) => d === p.every) ? CADENCE : [...CADENCE, [p.every, `Every ${p.every} days`]];
  const places = S.workspaces.filter((w) => w.id !== 'zero');
  const events = [...p.interactions.map((i) => ({ at: i.date, i })), ...p.history.map((h) => ({ at: h.date, h })),
    ...p.mail.map((m) => ({ at: m.date, m }))].sort((a, b) => (a.at < b.at ? 1 : -1));
  const timeline = events.map(({ at, i, h, m }) => {
    if (m) {
      const ways = [m.sent ? `${m.sent} from you` : '', m.received ? `${m.received} from them` : '', m.url ? `<a href="${esc(m.url)}" target="_blank" rel="noopener">open</a>` : ''].filter(Boolean).join(' · ');
      return `<div class="tl"><span class="cond when">${fullDay(at)}</span><span class="cond mu how">email</span><span class="what">${esc(m.subject || '(no subject)')}${ways ? `<br><small class="mu">${ways}</small>` : ''}</span></div>`;
    }
    if (h) return `<div class="tl"><span class="cond when">${fullDay(at)}</span><span class="cond mu how">change</span><span class="what mu">${esc(FACT[h.field] || h.field)} was ${esc(h.was)}, now ${esc(h.now)} (${esc(sourceName(h.by))})</span></div>`;
    const place = S.workspaces.find((w) => w.id === i.workspace);
    const extra = [i.with.length ? 'with ' + i.with.map((x) => link(x.id, x.name)).join(', ') : '', place ? esc(place.name) : '',
      place && i.thread ? `<a href="#/w/${place.id}/t/${esc(i.thread)}">thread</a>` : '', citeLinks(i.cite)].filter(Boolean).join(' · ');
    return `<div class="tl"><span class="cond when">${fullDay(at)}</span><span class="cond mu how">${esc(i.channel)}</span>
      <span class="what">${esc(i.summary)}${extra ? `<br><small class="mu">${extra}</small>` : ''}</span><button class="adv" data-unlog="${esc(i.id)}">Remove</button></div>`;
  }).join('');
  const known = (p.known && p.known.lines) || [];
  const upcoming = p.upcoming.map((u) => {
    const place = S.workspaces.find((w) => w.id === u.workspace);
    const extra = [u.owner === 'agent' ? 'for an agent' : '', place && u.workspace !== wid ? esc(place.name) : '', u.status === 'block' ? 'blocked' : '',
      place && u.thread ? `<a href="#/w/${place.id}/t/${esc(u.thread)}">thread</a>` : ''].filter(Boolean).join(' · ');
    return `<div class="tl"><span class="cond when">${u.when ? fullDay(u.when.slice(0, 10)) : 'No date'}</span><span class="cond mu how">${u.type}</span>
      <span class="what">${esc(u.title)}${extra ? `<br><small class="mu">${extra}</small>` : ''}</span></div>`;
  }).join('');
  const seen = p.sources.map((s) => {
    const says = Object.entries(s.fields).filter(([k, v]) => FACT[k] && v !== p[k]).map(([k, v]) => `${FACT[k].toLowerCase()} “${v}”`);
    return sourceName(s.source) + (says.length ? `, which says ${says.join(', ')}` : '');
  });
  $('#main').innerHTML = `<div class="page stack" style="max-width:820px">
    <div class="head" style="padding-bottom:0;align-items:flex-start">
      <div><h1>${esc(p.name)}</h1>${sub ? `<div class="mu" style="padding-top:6px">${esc(sub)}</div>` : ''}</div>
      <div class="inline"><button data-go="${base()}/people" data-layer="ctrl" data-key="c">All people</button><button id="ptalk" data-layer="ctrl" data-key="k">Talk about them</button><button class="adv hard" id="pdel">Delete</button><button class="pill" id="pedit" data-layer="ctrl" data-key="e">Edit</button></div>
    </div>
    <div class="inline" style="padding:8px 0"><span class="${isDue(p) ? 'on' : 'mu'}">${p.last ? 'Last contact ' + ago(p.last) : 'No contact logged yet'}${isDue(p) ? ' · time to get in touch' : p.due_in != null ? ` · next in ${p.due_in} days` : ''}</span>
      <select class="field" id="pevery" aria-label="Keep in touch" style="flex:0 0 190px">${cadence.map(([d, label]) => `<option value="${d}" ${d === p.every ? 'selected' : ''}>${label}</option>`).join('')}</select></div>
    ${facts.length ? `<dl class="facts">${facts.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>` : ''}
    ${places.length ? `<div class="inline" style="gap:8px"><span class="mu" style="flex:0 0 120px;font-size:14px">Workspaces</span>${places.map((w) => `<button class="tagb" aria-pressed="${p.workspaces.includes(w.id)}" data-ws="${esc(w.id)}">${esc(w.name)}</button>`).join('')}</div>` : ''}
    ${p.notes ? `<div class="msg"><div class="body doc">${md(p.notes)}</div></div>` : ''}
    <h2 style="padding-top:20px">What we know</h2>
    ${known.length ? `<ul class="known">${known.map((l) => `<li>${esc(l)}</li>`).join('')}</ul>`
      : '<div class="note">Swim writes this from what is logged with them, the mail you exchanged and the threads they came up in.</div>'}
    ${known.length ? '<div class="mu" style="font-size:13px">A summary Swim writes again from the sources, to find your way. The timeline points to the sources themselves.</div>' : ''}
    ${upcoming ? `<h2 style="padding-top:20px">Coming up</h2><div>${upcoming}</div>` : ''}
    <h2 style="padding-top:20px">Timeline</h2>
    <form class="inline" id="plog"><input class="field" type="date" id="ldate" value="${today()}" aria-label="Date" style="flex:0 0 160px" required>
      <select class="field" id="lchan" aria-label="How" style="flex:0 0 130px">${CHANNELS.map((c) => `<option>${c}</option>`).join('')}</select>
      <input class="field" id="lsum" placeholder="What it was about" aria-label="What happened" style="flex-grow:4" autocomplete="off" required><button class="pill">Log</button></form>
    <div>${timeline || '<div class="tl mu">Nothing yet. Log it here, or tell the agent in a thread that you talked with them.</div>'}</div>
    <div id="plinks"></div>
    <h2 style="padding-top:20px">Links to other people</h2>
    <div>${p.relations.map((r, n) => `<div class="tl"><span class="what"><span class="mu">${esc(r.kind)}</span> ${link(r.to, r.name)}</span><button class="adv" data-unrel="${n}">Remove</button></div>`).join('')}
      ${p.incoming.map((x) => `<div class="tl"><span class="what">${link(x.id, x.name)} <span class="mu">${esc(x.kind)} ${esc(p.name)}</span></span></div>`).join('')}</div>
    <form class="inline" id="prel"><input class="field" id="rkind" placeholder="How, for example: introduced by" aria-label="How they are linked" autocomplete="off" required>
      <input class="field" id="rwho" list="rnames" placeholder="Who" aria-label="Who" autocomplete="off" required><datalist id="rnames"></datalist><button class="pill">Link</button></form>
    ${seen.length ? `<div class="note" style="padding-top:20px">Also seen in ${esc(seen.join('; '))}.</div>` : ''}
    ${p.merges.map((m) => `<div class="note">Merged with another card of ${esc(m.name)} on ${fullDay(m.date)}. <button class="adv" data-unmerge="${esc(m.id)}">Undo</button></div>`).join('')}
  </div>`;
  linksDraw($('#plinks'), `swim:person/${pid}`, 'h2');
  $('#pedit').onclick = () => personForm(p);
  $('#ptalk').onclick = () => { S.draft = `About ${p.name} (person ${p.id} in People): `; go(`${base()}/new`); };
  $('#pdel').onclick = () => guard(async () => {
    if (!confirm(`Delete ${p.name}? What you logged with them alone goes too, and the next import will not bring them back.`)) return;
    await api(`/people/${pid}`, 'DELETE');
    go(`${base()}/people`);
  });
  $('#main').querySelectorAll('[data-dropdomain]').forEach((b) => {
    b.onclick = () => guard(async () => {
      const d = b.dataset.dropdomain, got = await api(`/people/domain/${encodeURIComponent(d)}`);
      const names = got.people.map((x) => x.name), n = names.length;
      if (!confirm(`Take ${d} out of People? ${n === 1 ? names[0] : `These ${n} people: ${names.slice(0, 8).join(', ')}${n > 8 ? '…' : ''}`}.\n\nWhoever has only addresses at ${d} is deleted; the others keep their other addresses. Mail from ${d} is then read as a stranger's, so Zero can call it cold.`)) return;
      const r = await api('/people/domain/remove', 'POST', { domain: d });
      if (r.removed.includes(p.name)) go(`${base()}/people`); else await redraw();
    });
  });
  $('#pevery').onchange = () => save({ every: +$('#pevery').value });
  $('#main').querySelectorAll('[data-ws]').forEach((b) => {
    b.onclick = () => save({ workspaces: p.workspaces.includes(b.dataset.ws) ? p.workspaces.filter((w) => w !== b.dataset.ws) : [...p.workspaces, b.dataset.ws] });
  });
  $('#plog').onsubmit = (e) => {
    e.preventDefault();
    guard(async () => {
      await api('/interactions', 'POST', { people: [pid], date: $('#ldate').value, channel: $('#lchan').value, summary: $('#lsum').value, workspace: wid === 'zero' ? '' : wid });
      await redraw();
    });
  };
  $('#main').querySelectorAll('[data-unlog]').forEach((b) => {
    b.onclick = () => guard(async () => { if (confirm('Remove this entry from the timeline?')) { await api(`/interactions/${b.dataset.unlog}`, 'DELETE'); await redraw(); } });
  });
  const mine = p.relations.map(({ to, kind }) => ({ to, kind }));
  $('#main').querySelectorAll('[data-unrel]').forEach((b) => { b.onclick = () => save({ relations: mine.filter((_, n) => n !== +b.dataset.unrel) }); });
  $('#rwho').onfocus = () => guard(async () => {   /* everyone's name, asked for once the field is used */
    if ($('#rnames').childElementCount) return;
    const all = (await api('/people?limit=5000')).people.filter((x) => x.id !== pid);
    PP.names = new Map(all.map((x) => [x.name + (x.company ? ' · ' + x.company : ''), x.id]));
    if ($('#rnames')) $('#rnames').innerHTML = [...PP.names.keys()].map((n) => `<option value="${esc(n)}">`).join('');
  });
  $('#prel').onsubmit = (e) => {
    e.preventDefault();
    const to = PP.names && PP.names.get($('#rwho').value);
    if (!to) return alert('Pick someone from the list. Add them to People first if they are not there.');
    save({ relations: [...mine, { to, kind: $('#rkind').value }] });
  };
  $('#main').querySelectorAll('[data-unmerge]').forEach((b) => {
    b.onclick = () => guard(async () => { await api('/people/unmerge', 'POST', { text: b.dataset.unmerge }); await redraw(); });
  });
}

/* Adding a person, or editing one. Only what was changed is sent: a fact the owner sets is theirs
   from then on, and no import changes it. */
function personForm(p) {
  const fill = !p && PP.prefill;   /* someone picked among the people the owner wrote to */
  PP.prefill = null;
  const text = (k) => (p ? (Array.isArray(p[k]) ? p[k].join(', ') : p[k]) : fill && fill[k] ? [].concat(fill[k]).join(', ') : '');
  const input = (k, label, hint = '') => `<label class="pf"><span class="mu">${label}</span><input class="field" id="f_${k}" value="${esc(text(k))}" placeholder="${esc(hint)}" autocomplete="off" spellcheck="false"></label>`;
  const back = () => (p ? person(p.id) : go(`${base()}/people`));
  $('#main').innerHTML = `<div class="page stack" style="max-width:720px">
    <div class="head" style="padding-bottom:8px"><h1>${p ? esc(p.name) : 'New person'}</h1>
      <div class="inline"><button id="cancel" data-layer="ctrl" data-key="c">Cancel</button><button class="pill" id="save" data-layer="ctrl" data-key="s">Save</button></div></div>
    <div id="known"></div>
    ${input('name', 'Name')}${p ? '' : '<div id="psug"></div>'}${input('role', 'Role')}${input('company', 'Company')}${input('city', 'City')}
    ${input('emails', 'Emails', 'Separate several with commas')}${input('phones', 'Phones')}${input('links', 'Links', 'LinkedIn or other profile addresses')}
    ${input('tags', 'Tags', 'investor, client, friend')}${input('birthday', 'Birthday', 'YYYY-MM-DD, or --MM-DD without the year')}
    <label class="pf"><span class="mu">Notes</span><textarea class="field" id="f_notes" style="min-height:180px" placeholder="How you met, what they care about, what you promised"></textarea></label></div>`;
  $('#f_notes').value = text('notes');
  $('#f_name').focus();
  $('#cancel').onclick = back;
  if (!p) $('#f_name').oninput = () => { clearTimeout(PP.timer); PP.timer = setTimeout(() => guard(formSuggest), 160); };
  const send = (force) => guard(async () => {
    const body = {};
    ['name', 'role', 'company', 'city', 'birthday', 'notes'].forEach((k) => { const v = $(`#f_${k}`).value.trim(); if (v !== text(k).trim()) body[k] = v; });
    ['emails', 'phones', 'links', 'tags'].forEach((k) => { const v = split($(`#f_${k}`).value); if (v.join(', ') !== text(k)) body[k] = v; });
    if (p) { if (Object.keys(body).length) await api(`/people/${p.id}`, 'PATCH', body); return person(p.id); }
    if (!body.name) return $('#f_name').focus();
    try {
      const made = await api('/people', 'POST', { ...body, force, workspaces: S.route.wid === 'zero' ? [] : [S.route.wid] });
      go(`${base()}/people/${made.id}`);
    } catch (err) {
      if (err.status !== 409) throw err;   /* they may already be here: show who, and let the owner insist */
      $('#known').innerHTML = `<div class="note on">They may already be here: ${err.data.people.slice(0, 8).map((x) => `<a href="${base()}/people/${x.id}">${esc(x.name)}${x.company ? ', ' + esc(x.company) : ''}</a>`).join(' · ')}. <button id="force">Add as someone else</button></div>`;
      $('#force').onclick = () => send(true);
    }
  });
  $('#save').onclick = () => send(false);
}

/* As a name is typed: who it could be, in the address book (linked here with a click) or among the
   people the owner wrote to (the form is filled in). */
async function formSuggest() {
  const wid = S.route.wid, q = $('#f_name') && $('#f_name').value.trim(), seq = ++PP.seq;
  if (!q) { $('#psug').innerHTML = ''; return; }
  const sug = await api(`/people/suggest?ws=${encodeURIComponent(wid)}&q=${encodeURIComponent(q)}&limit=5`);
  if (seq !== PP.seq || !$('#psug')) return;
  const here = wid === 'zero' ? '' : esc(ws().name);
  const rows = sug.people.map((x) => `<button class="row person" data-link="${esc(x.id)}"><span class="from"><span class="nm">${esc(x.name)}</span></span>
      <span class="text"><span class="title">${esc([x.role, x.company].filter(Boolean).join(', '))}</span><span class="preview">In your address book · add to ${here}</span></span></button>`).join('')
    + mailRows(sug.mail);
  $('#psug').innerHTML = rows ? `<div class="section"><div class="label">Already known</div>${rows}</div>` : '';
  $('#psug').querySelectorAll('[data-link]').forEach((b) => {
    b.onclick = () => guard(async () => { await api(`/people/${b.dataset.link}`, 'PATCH', { link: wid }); go(`${base()}/people/${b.dataset.link}`); });
  });
  $('#psug').querySelectorAll('[data-mail]').forEach((b) => {
    b.onclick = () => {
      const m = PP.mail[+b.dataset.mail];
      $('#f_name').value = m.name;
      $('#f_emails').value = [...split($('#f_emails').value), m.address].filter((v, n, all) => all.indexOf(v) === n).join(', ');
      $('#psug').innerHTML = '';
    };
  });
}

/* ------------------------------------------------------------ duplicates */
async function peopleDuplicates() {
  const pairs = await api('/people/duplicates'), shown = pairs.slice(0, 50);
  const card = (c) => `<div class="pcard"><div class="on">${esc(c.name)}</div><div class="mu">${esc([c.role, c.company, c.city].filter(Boolean).join(', '))}</div>
    <div class="cond mu">${esc([...c.emails, ...c.phones, ...c.links].join(' · '))}</div><div class="cond mu">${c.sources.length ? 'From ' + esc(c.sources.map(sourceName).join(', ')) : 'Added by hand'}</div></div>`;
  $('#main').innerHTML = `<div class="page stack" style="max-width:920px">
    <div class="head" style="padding-bottom:8px"><h1>Listed twice?</h1><button data-go="${base()}/people" data-layer="ctrl" data-key="c">All people</button></div>
    <div class="note">These pairs share a name, or an address under different names. Swim never decides that for you. "Same person" makes them one, and can be undone from their page. "Different people" stops asking.</div>
    <div>${shown.map((d, n) => `<div class="dup">${card(d.a)}${card(d.b)}<div class="acts"><span class="cond mu">${esc(d.why)}</span><button class="pill" data-same="${n}">Same person</button><button data-diff="${n}">Different people</button></div></div>`).join('')
      || '<div class="mu">Nobody is listed twice.</div>'}</div>
    ${pairs.length > shown.length ? `<div class="note">And ${pairs.length - shown.length} more after these.</div>` : ''}</div>`;
  const act = (attr, path) => $('#main').querySelectorAll(`[data-${attr}]`).forEach((b) => {
    b.onclick = () => guard(async () => { const d = shown[+b.dataset[attr]]; await api(path, 'POST', { a: d.a.id, b: d.b.id }); await peopleDuplicates(); });
  });
  act('same', '/people/merge');
  act('diff', '/people/distinct');
}

/* ---------------------------------------------------------------- import */
function peopleImport() {
  $('#main').innerHTML = `<div class="page stack" style="max-width:720px" id="pimport">
    <div class="head" style="padding-bottom:8px"><h1>Import people</h1><button data-go="${base()}/people" data-layer="ctrl" data-key="c">All people</button></div>
    <div class="note">People are added to your address book once. Importing again only adds what is new, and never changes what you wrote yourself. Two cards become one person when they share an email, a phone or a profile link under names that agree. The others are listed for you to decide.</div>
    ${S.host && (!S.host.local || S.host.platform !== 'darwin') ? `<h2 style="padding-top:16px">Your Mac's Contacts</h2>
    <div class="note">Swim runs on another machine, so it cannot read Contacts itself. On your Mac, open Contacts, select all, then File, Export, Export vCard, and drop the file below.</div>` : `<h2 style="padding-top:16px">This Mac's Contacts</h2>
    <div class="inline"><button class="pill" id="imac">Import from Contacts</button><span class="note">macOS asks once whether Swim may read Contacts.</span></div>`}
    <h2 style="padding-top:16px">A file</h2>
    <div class="inline"><label class="pill pfile">Choose a file<input type="file" id="ifile" accept=".vcf,.vcard,.csv" hidden></label><span class="note">A vCard file (.vcf) from iCloud, Google or a phone, or LinkedIn's Connections.csv. You can also drop it on this page.</span></div>
    <div class="note">To get LinkedIn's file: on LinkedIn, open Settings &amp; Privacy, then Data privacy, then Get a copy of your data, and ask for Connections. LinkedIn emails a link to it.</div>
    <div id="iresult" aria-live="polite"></div></div>`;
  const page = $('#pimport');
  const run = (label, fn) => guard(async () => {
    $('#iresult').innerHTML = `<div class="note">${label}</div>`;
    try {
      const r = await fn();
      $('#iresult').innerHTML = `<div class="note on">From ${esc(sourceName(r.source))}: ${r.added} added, ${r.updated} updated, ${r.same} already there${r.skipped ? `, ${r.skipped} left out (no name, a company card, or deleted here before)` : ''}.
        ${r.duplicates ? `<a href="${base()}/people/duplicates">${r.duplicates === 1 ? 'One person may be listed twice' : `${r.duplicates} people may be listed twice`}: review</a>` : ''}</div>`;
    } catch (err) { $('#iresult').innerHTML = ''; throw err; }
  });
  const file = (f) => run(`Reading ${esc(f.name)}…`, async () => {
    const res = await fetch(`/api/people/import?name=${encodeURIComponent(f.name)}`, { method: 'POST', headers: { 'X-Swim': '1', 'Content-Type': 'application/octet-stream' }, body: f });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || res.statusText);
    return data;
  });
  if ($('#imac')) $('#imac').onclick = () => run('Reading Contacts. If macOS asks for permission, answer it…', () => api('/people/import/contacts', 'POST', {}));
  $('#ifile').onchange = () => { if ($('#ifile').files[0]) file($('#ifile').files[0]); $('#ifile').value = ''; };
  /* A file dropped on this page is imported; anywhere else it is attached to the chat. */
  page.ondragover = (e) => { if (!dragsFiles(e)) return; e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = 'copy'; page.classList.add('kdrop'); };
  page.ondragleave = (e) => { if (!page.contains(e.relatedTarget)) page.classList.remove('kdrop'); };
  page.ondrop = (e) => {
    if (!dragsFiles(e)) return;
    e.preventDefault(); e.stopPropagation();
    F.drag = 0; dropping(false); page.classList.remove('kdrop');
    if (e.dataTransfer.files[0]) file(e.dataTransfer.files[0]);
  };
}
