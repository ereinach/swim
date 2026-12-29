/* Administration: a workspace's books, shown when it has the panel switched on (books.py). Four tabs over four
   kinds of records: invoices (money in, money out), payments, filings (the tax returns) and facts.
   Every sum comes from the server, in cents. What an agent or the intake (intake.py: a receipt dropped here, the mail read each morning) proposed waits here
   for the owner: Confirm or Delete on an invoice, Right or Fix on what a payment settles. A filed return shows what is
   left to remit until its payment closes it. Loaded before core.js, whose helpers it uses when a page is drawn. */
'use strict';

const BOOKS = { data: null, agents: [] };
const BKTABS = [['in', 'Money in'], ['out', 'Money out'], ['pay', 'Payments'], ['filings', 'Filings'], ['facts', 'Facts']];
const BKSTATE = { open: 'Open', part: 'Part paid', late: 'Late', paid: 'Paid' };
/* what draws each tab; a tab drawn by a file of its own is added here */
const BKDRAW = { in: (t) => bkInvoices(t), out: (t) => bkInvoices(t), pay: () => bkPayments(), filings: () => bkFilings(), facts: () => bkFacts() };
const bkPath = (rest = '') => `/ws/${S.route.wid}/books${rest}`;
const bkRec = (kind, id = '') => `/ws/${S.route.wid}/records/${kind}${id ? '/' + id : ''}`;
const bkMoney = (c) => `${c < 0 ? '-' : ''}${Math.floor(Math.abs(c) / 100).toLocaleString('en-CA')}.${String(Math.abs(c) % 100).padStart(2, '0')}`;
/* an amount as typed, "1,234.56" or "1 234,56", in cents */
function bkCents(text) {
  let t = String(text || '').replace(/[^\d,.-]/g, '');
  if (/,\d{1,2}$/.test(t)) t = t.replace(/\./g, '').replace(',', '.');
  const n = Math.round(parseFloat(t.replace(/,/g, '')) * 100);
  return Number.isFinite(n) ? n : 0;
}
const bkDay = (d) => (d ? new Date(d + 'T00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '');
const bkToday = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
/* a pointer shows its passage (sources.js); a web address opens */
const bkSource = (ref) => (/^https?:\/\//i.test(ref) ? window.open(ref, '_blank') : showSource(ref));
const bkWho = (r) => (r.created.by === 'you' ? '' : r.created.by);

async function books() {
  const arg = S.route.arg || 'in';
  const [data, team] = await Promise.all([api(bkPath()), api(`/ws/${S.route.wid}/agents`).catch(() => ({ agents: [] }))]);
  if (S.route.page !== 'books' || (S.route.arg || 'in') !== arg) return;   /* the owner moved on while it loaded */
  BOOKS.data = data; BOOKS.agents = team.agents || [];
  if (arg.startsWith('new-')) return bkForm(null, arg.slice(4));
  if (arg.startsWith('i-')) { const r = data.invoices.find((x) => x.id === arg); return r ? bkForm(r, r.fields.direction) : go(`${base()}/books`); }
  const tab = BKTABS.some(([t]) => t === arg) ? arg : 'in';
  const wait = data.payments.filter((p) => !p.fields.confirmed).length, prop = (side) => data.invoices.filter((r) => r.fields.direction === side && !r.fields.confirmed).length;
  const count = { in: prop('in'), out: prop('out'), pay: wait };
  const next = data.periods.find((p) => p.over && !(p.filing && p.filing.fields.status === 'filed'));
  $('#main').innerHTML = `<div class="page">
    <div class="head" style="padding-bottom:16px"><h1>Administration</h1>
      <div class="inline"><a class="outline bkbtn" href="/api${bkPath('/export.csv')}" download>Export CSV</a>
        <button data-go="${base()}/books/new-out">Add bill</button><button class="pill" data-go="${base()}/books/new-in" data-layer="ctrl" data-key="n">Add invoice</button></div></div>
    <div class="bksum">
      <div><span class="mu">Owed to you</span><b>${bkMoney(data.owed.in)}</b>${data.owed.late ? `<span class="late">${bkMoney(data.owed.late)} late</span>` : ''}</div>
      <div><span class="mu">You owe</span><b>${bkMoney(data.owed.out)}</b></div>
      ${next ? `<div><span class="mu">Return due ${esc(bkDay(next.due))}</span><b>${bkMoney(next.figures.total)}</b><span class="${next.due < bkToday() ? 'late' : 'mu'}">${esc(bkDay(next.start))} to ${esc(bkDay(next.end))}</span></div>` : ''}
      ${(data.remit || []).slice(0, 1).map((x) => `<div><span class="mu">${x.left > 0 ? 'Remittance to pay' : 'Refund to come'}${data.remit.length > 1 ? ` (${data.remit.length})` : ''}</span><b>${bkMoney(Math.abs(x.left))}</b><span class="${x.left > 0 && x.due < bkToday() ? 'late' : 'mu'}">${x.left > 0 ? `Due ${esc(bkDay(x.due))}` : `${esc(bkDay(x.start))} to ${esc(bkDay(x.end))}`}</span></div>`).join('')}</div>
    <div class="panels" role="tablist" style="padding-left:0">${BKTABS.map(([t, label]) => `<button role="tab" aria-selected="${t === tab}" class="${t === tab ? 'on' : ''}" data-go="${base()}/books/${t}">${label}${count[t] ? `<span class="cond" title="Waiting for you">${count[t]}</span>` : ''}</button>`).join('')}</div>
    <div id="bkbody"></div></div>`;
  BKDRAW[tab](tab);
}
const bkAgain = () => guard(books);

/* ---------------------------------------------------------------- invoices */
function bkInvoices(side) {
  const rows = BOOKS.data.invoices.filter((r) => r.fields.direction === side);
  const row = (r) => { const f = r.fields, left = r.total - r.got;
    return `<div class="bkrow ${r.state}${f.confirmed ? '' : ' prop'}">
      <button class="tt" data-go="${base()}/books/${r.id}"><b>${esc(f.party || 'No name')}</b> ${esc(f.title)}${f.number ? ` <span class="mu">${esc(f.number)}</span>` : ''}</button>
      ${f.confirmed ? '' : `<span class="cond why">Proposed${bkWho(r) ? ` by ${esc(bkWho(r))}` : ''}</span><button class="cond" data-ok="${r.id}">Confirm</button><button class="cond adv" data-del="${r.id}">Delete</button>`}
      ${f.source ? `<button class="cond" data-src="${esc(f.source)}" title="Where it comes from">Source</button>` : ''}
      <span class="cond mu">${esc(bkDay(f.issued))}</span>
      ${f.confirmed && r.state !== 'paid' ? `<button class="cond out" data-paid="${r.id}" title="All of what is left, ${bkMoney(left)}, today">Mark paid</button>` : ''}
      <span class="cond st">${r.state === 'late' ? `Late since ${esc(bkDay(f.due))}` : r.state === 'open' && f.due ? `Due ${esc(bkDay(f.due))}` : BKSTATE[r.state]}</span>
      <span class="amt">${bkMoney(r.total)}</span></div>`; };
  const it = BOOKS.data.intake || { unread: [] };
  const when = (at) => new Date(at).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
  const said = it.running ? 'Reading your mail…' : it.error ? `<span class="late">Stopped: ${esc(it.error)}</span> It carries on from there next time.`
    : it.at ? `Mail read ${esc(when(it.at))}: ${it.read} looked at${it.files ? `, ${it.files} attachment${it.files > 1 ? 's' : ''} opened` : ''}, ${it.proposed} proposed.${it.missed ? ` <span class="late">An attachment could not be fetched: ${esc(it.missed)}</span>` : ''} Read again each morning.` : 'Your mail is read each morning for invoices and bills.';
  const intake = `<form class="inline bkdrop" id="bkrcpt"><input type="file" id="bkrfile" accept=".pdf,image/*,.txt,.html,.eml" multiple aria-label="A receipt, a bill or an invoice">
      <button class="outline">${BOOKS.reading ? 'Reading…' : 'Read it'}</button>
      ${it.mail ? `<button type="button" class="cond" id="bkmail" ${it.running ? 'disabled' : ''}>Read mail now</button><span class="note">${said}</span>`
        : `<span class="note">${side === 'in' ? 'An invoice as a PDF or a photo: it is read and proposed here, with its tax.' : 'A receipt or a bill as a PDF or a photo: it is read and proposed here, with its tax.'}</span>`}</form>
    ${it.unread.length ? `<div class="bkmiss" style="margin:0 14px 28px"><span class="mu">Mail that holds an invoice in an attachment Swim could not fetch. Drop the file above.</span>${it.unread.map((u) => `<div class="inline"><span>${esc(u.from)}: ${esc(u.subject)} <span class="mu">${esc(bkDay(u.date))}</span></span><button class="cond" data-src="swim:mail/${S.route.wid}/${esc(u.key)}">Open</button><button class="cond" data-dismiss="${esc(u.key)}">Dismiss</button></div>`).join('')}</div>` : ''}`;
  $('#bkbody').innerHTML = intake + (rows.length ? rows.map(row).join('')
    : `<div class="empty"><span>${side === 'in' ? 'No invoice yet. Add one, connect Stripe or Wave under Payments, or drop one above: what is read waits here for you to confirm.' : 'No bill yet. Add one, or drop its receipt above (or in a thread).'}</span></div>`);
  $('#bkrcpt').onsubmit = (e) => { e.preventDefault(); guard(async () => {
    const files = [...$('#bkrfile').files];
    if (!files.length) return $('#bkrfile').click();
    BOOKS.reading = true; bkInvoices(side);
    const told = [];
    try {
      for (const file of files) {
        const res = await fetch(`/api/ws/${S.route.wid}/uploads?name=${encodeURIComponent(file.name)}`, { method: 'POST', headers: { 'X-Swim': '1', 'Content-Type': file.type || 'application/octet-stream' }, body: file });
        const up = await res.json().catch(() => ({}));
        if (!res.ok) { told.push(`${file.name}: ${up.detail || res.statusText}`); continue; }
        const got = await api(bkPath('/receipt'), 'POST', { upload: up.id }).catch((err) => ({ none: err.message }));
        told.push(`${file.name}: ${got.invoice ? `proposed, ${got.invoice.fields.party || got.invoice.fields.title}` : got.known ? `already there (${got.known.fields.party || got.known.fields.title})` : got.none}`);
      }
    } finally { BOOKS.reading = false; }
    alert(told.join('\n'));
    await books();
  }); };
  if ($('#bkmail')) $('#bkmail').onclick = () => guard(async () => { await api(bkPath('/intake'), 'POST', {}); await books(); });
  $('#bkbody').onclick = (e) => guard(async () => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.src) return bkSource(b.dataset.src);
    if (b.dataset.dismiss) { await api(bkPath('/intake/dismiss'), 'POST', { key: b.dataset.dismiss }); return books(); }
    if (b.dataset.ok) await api(bkRec('invoice', b.dataset.ok), 'PATCH', { fields: { confirmed: true } });
    else if (b.dataset.del) { if (!confirm('Delete it? This cannot be undone here.')) return; await api(bkRec('invoice', b.dataset.del), 'DELETE'); }
    else if (b.dataset.paid) { const r = BOOKS.data.invoices.find((x) => x.id === b.dataset.paid), left = r.total - r.got;
      await api(bkRec('payment'), 'POST', { fields: { date: bkToday(), amount: side === 'in' ? left : -left, invoice: r.id, label: 'Marked paid by hand' } }); }
    else return;
    await books();
  });
}

function bkForm(r, side) {
  const reg = BOOKS.data.regime, taxes = reg ? reg.taxes : [];
  const f = r ? r.fields : { title: '', direction: side === 'out' ? 'out' : 'in', party: '', number: '', issued: bkToday(), due: '', subtotal: 0, taxes: {}, category: '', source: '', note: '', currency: (reg && reg.currency) || 'CAD' };
  const back = () => go(`${base()}/books/${f.direction}`);
  const inp = (id, label, value, type = 'text', more = '') => `<label class="pf"><span class="mu">${label}</span><input class="field" id="${id}" type="${type}" value="${esc(value)}" autocomplete="off" ${more}></label>`;
  const codes = [...new Set([...taxes.map((t) => t.code), ...Object.keys(f.taxes)])];
  const tname = (c) => (taxes.find((t) => t.code === c) || { name: c.toUpperCase() }).name;
  $('#main').innerHTML = `<div class="page stack" style="max-width:720px">
    <div class="head" style="padding-bottom:8px"><h1>${r ? esc(f.title) : f.direction === 'in' ? 'New invoice' : 'New bill'}</h1>
      <div class="inline"><button id="cancel" data-layer="ctrl" data-key="c">Cancel</button><button class="pill" id="save" data-layer="ctrl" data-key="s">Save</button></div></div>
    ${r && !f.confirmed ? `<div class="note">Proposed${bkWho(r) ? ` by ${esc(bkWho(r))}` : ''}: it counts for nothing until you save it here or confirm it in the list.</div>` : ''}
    ${inp('b_title', 'What it is for', f.title)}
    <div class="tkrow">${inp('b_party', f.direction === 'in' ? 'Who owes it' : 'Who it is owed to', f.party)}${inp('b_number', 'Number', f.number)}${inp('b_issued', 'Issued', f.issued, 'date')}${inp('b_due', 'Due', f.due || '', 'date')}</div>
    <div class="tkrow">${inp('b_sub', 'Before tax', r ? bkMoney(f.subtotal) : '', 'text', 'inputmode="decimal"')}
      ${codes.map((c) => inp(`b_tax_${c}`, tname(c), f.taxes[c] != null ? bkMoney(f.taxes[c]) : '', 'text', `inputmode="decimal" data-tax="${esc(c)}"`)).join('')}
      <label class="pf"><span class="mu">Total</span><div class="field" id="b_total" style="background:none;padding-left:0"></div></label></div>
    ${taxes.length ? '<div class="inline"><button class="outline" id="b_work">Work out the tax from the rates</button><span class="note">Leave a tax empty when there is none on it.</span></div>' : ''}
    <div class="tkrow" style="grid-template-columns:1fr 2fr">${inp('b_cat', 'Category', f.category)}${inp('b_source', 'Source (a pointer to the mail or the document)', f.source)}</div>
    <label class="pf"><span class="mu">Note</span><textarea class="field" id="b_note" style="min-height:90px"></textarea></label>
    ${r ? '<div id="b_links"></div>' : ''}
    ${r ? `<div class="inline" style="justify-content:space-between"><span class="note">${r.got ? `${bkMoney(r.got)} received of ${bkMoney(r.total)}. ` : ''}Added by ${esc(r.created.by)}.</span><button class="adv" id="remove">Remove</button></div>` : ''}</div>`;
  $('#b_note').value = f.note;
  if (r) linksDraw($('#b_links'), lkRecord('invoice', r.id));
  const read = () => {
    const tx = {};
    document.querySelectorAll('[data-tax]').forEach((el) => { if (el.value.trim()) tx[el.dataset.tax] = bkCents(el.value); });
    return { title: $('#b_title').value.trim(), direction: f.direction, party: $('#b_party').value.trim(), number: $('#b_number').value.trim(), issued: $('#b_issued').value,
      due: $('#b_due').value || null, subtotal: bkCents($('#b_sub').value), taxes: tx, category: $('#b_cat').value.trim(), source: $('#b_source').value.trim(), note: $('#b_note').value.trim(), confirmed: true };
  };
  const sum = () => { const x = read(); $('#b_total').textContent = bkMoney(x.subtotal + Object.values(x.taxes).reduce((a, b) => a + b, 0)); };
  $('#main').querySelectorAll('#b_sub, [data-tax]').forEach((el) => { el.oninput = sum; });
  sum();
  if ($('#b_work')) $('#b_work').onclick = () => { const sub = bkCents($('#b_sub').value);
    taxes.forEach((t) => { $(`#b_tax_${t.code}`).value = bkMoney(Math.round(sub * t.rate)); }); sum(); };
  if (!r) $('#b_title').focus();
  $('#cancel').onclick = back;
  $('#save').onclick = () => guard(async () => {
    const fields = read();
    if (!fields.title) return $('#b_title').focus();
    await (r ? api(bkRec('invoice', r.id), 'PATCH', { fields }) : api(bkRec('invoice'), 'POST', { fields }));
    back();
  });
  if ($('#remove')) $('#remove').onclick = () => guard(async () => {
    if (!confirm(`Remove "${f.title}"? This cannot be undone here.`)) return;
    await api(bkRec('invoice', r.id), 'DELETE'); back();
  });
}

/* ---------------------------------------------------------------- payments */
function bkPayments() {
  const inv = Object.fromEntries(BOOKS.data.invoices.map((r) => [r.id, r]));
  const open = BOOKS.data.invoices.filter((r) => r.state !== 'paid' && r.fields.confirmed);
  const fil = Object.fromEntries(BOOKS.data.filings.map((r) => [r.id, r])), hired = BOOKS.agents.find((a) => a.id === 'bookkeeper');
  const row = (p) => { const f = p.fields, to = f.invoice && inv[f.invoice], ret = f.filing && fil[f.filing];
    const fits = open.filter((r) => (r.fields.direction === 'in') === (f.amount > 0));
    return `<div class="bkrow${f.confirmed ? '' : ' prop'}">
      <span class="cond mu">${esc(bkDay(f.date))}</span>
      <span class="tt">${esc(f.label || 'No label')}${f.account ? ` <span class="mu">${esc(f.account)}</span>` : ''}</span>
      ${f.transfer ? `<span class="cond mu" title="Money moved between your own accounts: it is not income">Transfer${f.pair ? ', seen on both sides' : ''}</span>` : to ? `<button class="cond" data-go="${base()}/books/${to.id}" title="What it settles">${f.confirmed ? 'Paid' : 'Would pay'} ${esc(to.fields.party || to.fields.title)}</button>`
        : ret ? `<button class="cond" data-go="${base()}/books/filings" title="The return it remits">${f.confirmed ? (f.amount < 0 ? 'Remitted' : 'Refund of') : 'Would remit'} ${esc(bkDay(ret.fields.start))} to ${esc(bkDay(ret.fields.end))}</button>`
        : fits.length ? `<select class="cond" data-tie="${p.id}" aria-label="What it settles"><option value="">Settles nothing here</option>${fits.map((r) => `<option value="${r.id}">${esc(r.fields.party || r.fields.title)} · ${bkMoney(r.total - r.got)}</option>`).join('')}</select>` : '<span class="cond mu">Settles nothing here</span>'}
      ${f.confirmed ? '' : `${bkWho(p) ? `<span class="cond why">Read by ${esc(bkWho(p))}</span>` : ''}<button class="cond why" data-right="${p.id}">Right</button>${to || ret ? `<button class="cond" data-fix="${p.id}" title="It does not settle that">Fix</button>` : ''}`}
      <button class="cond" data-lksheet="payment/${p.id}" data-lktitle="${esc(f.label || 'Payment')}" title="What it links to, and what links to it">Links</button>
      <button class="cond adv out" data-del="${p.id}">Delete</button>
      <span class="amt">${bkMoney(f.amount)}</span></div>`; };
  const when = (at) => new Date(at).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
  const service = (v) => `<form class="inline bkdrop" data-svc="${v.id}" data-key="${v.key}"><b style="flex:0 0 70px">${esc(v.name)}</b>
      ${v.connected && !BOOKS.rekey ? `<button class="outline" data-sync="${v.id}">Read now</button><button type="button" class="cond" data-rekey>Change key</button>
        <span class="note">${v.last ? (v.last.error ? `<span class="late">${esc(v.last.error)}</span>` : `Read ${esc(when(v.last.at))}: ${v.last.added} invoices added, ${v.last.changed} changed, ${v.last.paid} paid${v.last.payouts ? `, ${v.last.payouts} payouts` : ''}.`) : 'Not read yet.'} Read again each morning.</span>`
      : `<input class="field" type="password" placeholder="${esc(v.key)}" aria-label="${esc(v.name)} key" autocomplete="off" style="max-width:260px"><button class="outline">Connect</button><span class="note">${esc(v.hint)} Swim only reads.</span>`}</form>`;
  let top = '';
  $('#bkbody').innerHTML = `${top}${(BOOKS.data.services || []).map(service).join('')}<form class="inline bkdrop" id="bkstmt"><input class="field" id="bkacct" placeholder="Account (Chequing, Stripe…)" aria-label="Account" style="max-width:260px">
      <input type="file" id="bkfile" accept=".csv,text/csv,text/plain" aria-label="A bank statement as CSV"><button class="outline">Read the statement</button>
      <span class="note">A CSV from your bank. A line that is exactly what an invoice waits for is proposed as its payment, or as the remittance of a filed return; money that came in and matches nothing is kept on its own.</span></form>
    <div class="inline bkdrop"><button class="outline" id="bkbank">Read a bank in the browser</button><span class="note">For a bank with no CSV and no key (Venn, an older bank): ${hired ? 'the bookkeeper' : 'an agent'} opens its transactions in this workspace's browser once you have signed in, and reads them in. It clicks nothing there.</span></div>
    ${BOOKS.data.payments.map(row).join('') || '<div class="empty"><span>No payment yet. Connect Stripe or Wave, drop a statement, mark an invoice paid, or let the bookkeeper read the payment notices in your mail.</span></div>'}`;
  $('#bkstmt').onsubmit = (e) => { e.preventDefault(); guard(async () => {
    const file = $('#bkfile').files[0];
    if (!file) return $('#bkfile').click();
    const got = await api(bkPath('/statement'), 'POST', { text: await file.text(), account: $('#bkacct').value.trim() });
    alert(`${got.matched} matched an invoice, ${got.unmatched} kept on their own${got.left ? `, ${got.left} went out with no bill here` : ''}${got.known ? `, ${got.known} already read` : ''}${got.transfers ? `, ${got.transfers} were a payout landing` : ''}.`);
    await books();
  }); };
  $('#bkbank').onclick = () => guard(async () => {
    const url = prompt('The address of your bank\'s site (app.venn.ca…):'); if (!url || !url.trim()) return;
    const name = prompt('What to call this account in the books:', 'Chequing'); if (name === null) return;
    const text = `Read my bank's transactions into the books\n\nOpen ${url.trim()} in the browser. I sign in myself: tell me when you wait for me. Then read the transactions of the account, back to the last payment the books hold for the account "${name.trim() || 'Bank'}" (three months when there is none), and send them to the books as lines, with that account name. Read only: click nothing that moves money. Say what you sent and what the books made of it.`;
    const t = await api(`/ws/${S.route.wid}/threads`, 'POST', hired ? { text, agent: 'bookkeeper' } : { text });
    go(`${base()}/t/${t.id}`);
  });
  const read = async (sid) => { const got = await api(bkPath(`/sync/${sid}`), 'POST', {}).catch((err) => ({ error: err.message })); await books(); if (got.error) alert(got.error); };
  document.querySelectorAll('#bkbody [data-svc]').forEach((form) => { form.onsubmit = (e) => { e.preventDefault(); guard(async () => {
    const field = form.querySelector('input');
    if (field) { if (!field.value.trim()) return field.focus(); await api(`/ws/${S.route.wid}/keys/${form.dataset.key}`, 'PUT', { text: field.value.trim() }); }
    BOOKS.rekey = false;
    await read(form.dataset.svc);
  }); }; });
  document.querySelectorAll('#bkbody [data-rekey]').forEach((b) => { b.onclick = () => { BOOKS.rekey = true; bkPayments(); }; });
  $('#bkbody').onchange = (e) => guard(async () => {
    const s = e.target.closest('[data-tie]'); if (!s || !s.value) return;
    await api(bkRec('payment', s.dataset.tie), 'PATCH', { fields: { invoice: s.value, confirmed: true } }); await books();
  });
  $('#bkbody').onclick = (e) => guard(async () => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.right) await api(bkRec('payment', b.dataset.right), 'PATCH', { fields: { confirmed: true } });
    else if (b.dataset.fix) await api(bkRec('payment', b.dataset.fix), 'PATCH', { fields: { invoice: null, filing: null, confirmed: true } });
    else if (b.dataset.del) { if (!confirm('Delete this payment?')) return; await api(bkRec('payment', b.dataset.del), 'DELETE'); }
    else return;
    await books();
  });
}

/* ---------------------------------------------------------------- filings */
function bkFilings() {
  const d = BOOKS.data, s = d.settings, hired = BOOKS.agents.find((a) => a.id === 'bookkeeper');
  const months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const opt = (v, label, cur) => `<option value="${esc(v)}" ${String(v) === String(cur) ? 'selected' : ''}>${esc(label)}</option>`;
  const block = (p) => { const fl = p.filing, filed = fl && fl.fields.status === 'filed';
    const lines = filed ? Object.entries(fl.fields.figures).map(([k, v]) => ({ box: '', label: k, amount: v })) : p.figures.lines;
    const byBox = Object.fromEntries((d.regime ? d.regime.lines : []).map((x) => [x.box || x.label, x]));
    return `<section class="bkperiod stack${filed ? ' done' : ''}">
      <div class="inline" style="justify-content:space-between"><h2>${esc(bkDay(p.start))} to ${esc(bkDay(p.end))}${fl ? ` <button class="cond" data-lksheet="filing/${fl.id}" data-lktitle="Return, ${esc(bkDay(p.start))} to ${esc(bkDay(p.end))}" title="What it links to, and what links to it">Links</button>` : ''}</h2>
        <span class="cond ${!filed && p.over && p.due < bkToday() ? 'late' : 'mu'}">${filed ? `Filed ${esc(bkDay(fl.fields.filed))}${fl.fields.confirmation ? `, ${esc(fl.fields.confirmation)}` : ''}` : p.over ? `Due ${esc(bkDay(p.due))}` : `Under way, due ${esc(bkDay(p.due))}`}</span></div>
      <div>${lines.map((x) => { const known = byBox[x.label] || x; return `<div class="bkline"><span class="cond mu">${esc(known.box || '')}</span><span>${esc(known.label)}</span><span class="amt">${bkMoney(x.amount)}</span></div>`; }).join('')}</div>
      ${p.missing.length ? `<div class="bkmiss"><span class="mu">To look at first</span>${p.missing.map((m) => `<div>${esc(m)}</div>`).join('')}</div>` : ''}
      ${filed || !p.over ? '' : `<div class="inline"><button class="pill" data-thread="${p.start}">${hired ? 'Have the bookkeeper file it' : 'Start a thread to file it'}</button>
        <button class="outline" data-filed="${p.start}">I filed it myself</button>${fl && fl.fields.receipt ? `<button class="cond" data-src="${esc(fl.fields.receipt)}">Receipt</button>` : ''}</div>`}
      ${filed ? `<div class="inline">${p.left > 0 ? `<span class="${p.due < bkToday() ? 'late' : ''}"><b>${bkMoney(p.left)}</b> to remit by ${esc(bkDay(p.due))}${p.paid ? `, ${bkMoney(p.paid)} paid` : ''}</span>
            <button class="pill" data-pay="${p.start}">${hired ? 'Pay it with the bookkeeper' : 'Start a thread to pay it'}</button><button class="outline" data-remit="${p.start}" title="All of what is left, today">Mark paid</button>`
          : p.left < 0 ? `<span><b>${bkMoney(-p.left)}</b> to come back to you</span><button class="outline" data-remit="${p.start}" title="It came in today">Mark received</button>`
          : fl.fields.remit ? `<span>${fl.fields.remit > 0 ? 'Paid' : 'Refund received'}, ${bkMoney(Math.abs(p.paid))}</span>` : '<span>Nothing to remit</span>'}
        ${fl.fields.receipt ? `<button class="cond" data-src="${esc(fl.fields.receipt)}">Receipt</button>` : ''}</div>` : ''}</section>`; };
  $('#bkbody').innerHTML = `<section class="stack" style="padding-bottom:32px"><div class="tkrow" style="grid-template-columns:2fr 1fr 1fr">
      <label class="pf"><span class="mu">Tax regime</span><select class="field" id="bkreg">${opt('', 'None', s.regime)}${Object.entries(d.regimes).map(([k, n]) => opt(k, n, s.regime)).join('')}</select></label>
      <label class="pf"><span class="mu">A return covers</span><select class="field" id="bkevery">${[[1, 'One month'], [3, 'Three months'], [12, 'One year']].map(([v, l]) => opt(v, l, s.every)).join('')}</select></label>
      <label class="pf"><span class="mu">Fiscal year starts in</span><select class="field" id="bkfiscal">${months.map((m, i) => opt(i + 1, m, s.fiscal)).join('')}</select></label></div>
      ${d.regime ? `<div class="note">${esc(d.regime.note || '')}</div>` : '<div class="note">Pick the regime you remit under: Swim then works out each period, its figures and when its return is due.</div>'}
      ${hired ? '' : '<div class="inline"><button class="outline" id="bkhire">Hire the bookkeeper</button><span class="note">A specialist that reads invoices and payments from your mail every week, chases what is late, and files each return with you in the browser. It sets its own rhythm on the calendar.</span></div>'}</section>
    ${d.periods.map(block).join('')}`;
  const set = () => guard(async () => { await api(bkPath('/settings'), 'PUT', { regime: $('#bkreg').value, every: +$('#bkevery').value, fiscal: +$('#bkfiscal').value }); await books(); });
  ['bkreg', 'bkevery', 'bkfiscal'].forEach((id) => { $('#' + id).onchange = set; });
  if ($('#bkhire')) $('#bkhire').onclick = () => guard(async () => { const a = await api(bkPath('/hire'), 'POST', {}); go(`${base()}/t/${a.setup_thread}`); });
  $('#bkbody').onclick = (e) => guard(async () => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.src) return bkSource(b.dataset.src);
    const p = d.periods.find((x) => x.start === (b.dataset.thread || b.dataset.filed || b.dataset.pay || b.dataset.remit)); if (!p) return;
    if (b.dataset.remit) {
      await api(bkRec('payment'), 'POST', { fields: { date: bkToday(), amount: -p.left, filing: p.filing.id, label: p.left > 0 ? `Remittance to ${d.regime.office}, marked paid by hand` : `Refund from ${d.regime.office}, marked received by hand` } });
      return books();
    }
    if (b.dataset.pay) {
      const text = `Pay the ${d.regime.name} remittance for ${p.start} to ${p.end}\n\nThe return is filed (filing ${p.filing.id}${p.filing.fields.confirmation ? `, confirmation ${p.filing.fields.confirmation}` : ''}). ${bkMoney(p.left)} is left to remit to ${d.regime.office} by ${p.due}. Open ${d.regime.portal} in the browser; I sign in myself. Take me to the payment of that return, check the amount it asks for against ours, and stop before the final step: paying is my click. The filing closes when the payment shows on a bank line.`;
      const t = await api(`/ws/${S.route.wid}/threads`, 'POST', hired ? { text, agent: 'bookkeeper' } : { text });
      return go(`${base()}/t/${t.id}`);
    }
    const fl = p.filing || await api(bkPath('/filings'), 'POST', { start: p.start });
    if (b.dataset.filed) {
      const number = prompt('The confirmation number the tax office gave you (or leave empty):'); if (number === null) return;
      await api(bkPath(`/filings/${fl.id}/filed`), 'POST', { confirmation: number.trim() });
      return books();
    }
    const text = `File the ${d.regime.name} return for ${p.start} to ${p.end}\n\nIts filing is ${fl.id}, due ${p.due}. Ask Swim for the period's figures and what is missing, go through what is missing with me, then fill the return in the portal of ${d.regime.office} (${d.regime.portal}) with the browser. I sign in myself. Stop before the final step and show me each line.`;
    const t = await api(`/ws/${S.route.wid}/threads`, 'POST', hired ? { text, agent: 'bookkeeper' } : { text });
    go(`${base()}/t/${t.id}`);
  });
}

/* ---------------------------------------------------------------- facts */
function bkFacts() {
  $('#bkbody').innerHTML = `${BOOKS.data.facts.map((r) => `<div class="bkrow"><span class="tt"><b>${esc(r.fields.title)}</b> ${esc(r.fields.value)}${r.fields.note ? ` <span class="mu">${esc(r.fields.note)}</span>` : ''}</span>
      <button class="cond out" data-copy="${esc(r.fields.value)}">Copy</button><button class="cond adv out" data-del="${r.id}">Delete</button></div>`).join('')
      || '<div class="empty"><span>What you are asked for again and again: the business number, the tax numbers, the fiscal year end, the bank, the accountant. Agents read them from here.</span></div>'}
    <form class="inline" id="bkfact" style="padding-top:24px"><input class="field" id="bkft" placeholder="What (QST number…)" aria-label="What" required><input class="field" id="bkfv" placeholder="Value" aria-label="Value" required><input class="field" id="bkfn" placeholder="Note" aria-label="Note"><button class="pill">Add</button></form>`;
  $('#bkfact').onsubmit = (e) => { e.preventDefault(); guard(async () => {
    await api(bkRec('fact'), 'POST', { fields: { title: $('#bkft').value, value: $('#bkfv').value.trim(), note: $('#bkfn').value.trim() } }); await books(); $('#bkft')?.focus();
  }); };
  $('#bkbody').onclick = (e) => guard(async () => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.copy != null && !b.dataset.del) { await navigator.clipboard.writeText(b.dataset.copy); b.textContent = 'Copied'; return; }
    if (b.dataset.del) { if (!confirm('Delete it?')) return; await api(bkRec('fact', b.dataset.del), 'DELETE'); await books(); }
  });
}
