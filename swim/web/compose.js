'use strict';
/* An email an agent wrote in its reply (an `email` block, swim/compose.py): a card the owner edits in place,
   then saves as a draft in the mailbox or sends. What they type is saved on the message as they type it (`emSave`,
   a moment after the last key, and when the card loses focus), so the agent reads it on its next turn; meanwhile the
   browser holds it, so a refresh of the thread or a reload keeps it. Once it has gone, the card shows it as it went.
   Its files: the attachments, listed under the text, each taken off with its ×; an image the text shows on its own line
   (`![alt](ref)`), drawn at its place. Both are read from the workspace by their ref (`emFile`). */
const EMB = {};   /* each workspace's mailboxes, asked once: [{id, app, name, alias}] */
const emKey = (t, m, k) => `em:${t.id}:${m.id}:${k}`;
const emEdit = (key) => JSON.parse(localStorage.getItem(key) || 'null');
const emBoxName = (b) => b.alias ? `${b.alias} (${b.name || b.app})` : b.name || b.app;
function emPick(boxes, hint) {
  const h = String(hint || '').trim().toLowerCase();
  return (h && (boxes.find((b) => [b.alias, b.name, b.id].some((x) => (x || '').toLowerCase() === h)) || boxes.find((b) => (b.name || '').toLowerCase().includes(h)))) || boxes[0];
}
function emBoxes(sel, e, ed) {
  const boxes = EMB[S.route.wid];
  if (!boxes) return '<option value="">…</option>';
  if (!boxes.length) return '<option value="">No mailbox ticked in this workspace</option>';
  const on = (boxes.find((b) => b.id === (e.account || (ed && ed.account))) || emPick(boxes, e.from) || {}).id;
  return boxes.map((b) => `<option value="${esc(b.id)}" ${b.id === on ? 'selected' : ''}>${esc(emBoxName(b))}</option>`).join('');
}
/* The mailboxes, asked once per workspace; the cards drawn before they came get them then. */
function emLoad() {
  const wid = S.route.wid;
  if (EMB[wid] !== undefined) return;
  EMB[wid] = null;
  api(`/ws/${wid}/mailboxes`).then((boxes) => {
    EMB[wid] = boxes;
    document.querySelectorAll('.block.email select[data-ef="account"]').forEach((s) => {
      const card = s.closest('.block.email'), t = S.thread, m = t && t.messages.find((x) => `${t.id}:${x.id}` === card.dataset.block);
      if (m) s.innerHTML = emBoxes(s, m.emails[+card.dataset.em], emEdit(card.dataset.ekey));
    });
  }).catch(() => { delete EMB[wid]; });
}
const emSize = (n) => (n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB');
const emFile = (ref) => `/api/ws/${S.route.wid}/emails/file?ref=${encodeURIComponent(ref)}`;
const EMIMG = /^\s*!\[([^\]\n]*)\]\(([^)\n]+)\)\s*$/;
/* The text says a file goes with it, and none does: a word to the owner before it goes. */
const EMSAYS = /pi[eè]ces?[ -]jointes?|ci-joint|ci-dessous|en annexe|attached|attachment|enclosed|see below/i;
const emNoFile = (body, files) => EMSAYS.test(body) && !files.length && !String(body).split('\n').some((l) => EMIMG.test(l));
const emWarn = (body, files) => emNoFile(body, files) ? 'The text speaks of a file, and none goes with it.' : '';
/* The files the card carries: the email's own, less those the owner took off (kept in the browser as refs until saved). */
const emAttach = (e, ed) => (e.attach || []).filter((f) => !(ed && Array.isArray(ed.attach)) || ed.attach.includes(f.ref));
function emFiles(e, ed) {
  const files = emAttach(e, ed);
  if (!files.length && !(e.missing || []).length) return '';
  const chips = files.map((f) => `<span class="emchip" data-ref="${esc(f.ref)}"><a href="${esc(emFile(f.ref))}" target="_blank" rel="noopener">${esc(f.name)}</a><span class="mu">${esc(emSize(f.size || 0))}</span>${e.sent ? '' : `<button type="button" data-emrm aria-label="Take ${esc(f.name)} off" title="Take it off">×</button>`}</span>`).join('');
  return `<div class="ematt" data-ef="attach" data-refs="${esc(JSON.stringify(files.map((f) => f.ref)))}" aria-label="Attachments">${chips}</div>
    ${(e.missing || []).length && !e.sent ? `<div class="emwarn" role="status">Not found, so not attached: ${(e.missing).map(esc).join(', ')}</div>` : ''}`;
}
function emailCard(t, m, e, k) {
  emLoad();
  const key = emKey(t, m, k), ed = e.sent ? null : emEdit(key), v = (f) => (ed && ed[f] != null ? ed[f] : Array.isArray(e[f]) ? e[f].join(', ') : e[f] || '');
  const off = e.sent ? 'disabled' : '', box = (EMB[S.route.wid] || []).find((b) => b.id === e.account);
  const where = box ? emBoxName(box) : 'the mailbox';
  const state = e.failed ? `It did not go: ${esc(e.failed)}` : e.scheduled ? `Goes ${esc(emWhen(e.scheduled))}.` : e.sent ? `Sent from ${esc(where)} at ${esc(hour(e.sent))}.` : e.drafted ? `Saved in the drafts of ${esc(where)} at ${esc(hour(e.drafted))}.` : e.reply ? 'A reply in its conversation.' : '';
  const row = (f, label) => `<label class="emrow"><span>${label}</span><input data-ef="${f}" value="${esc(v(f))}" ${off} spellcheck="false"></label>`;
  const lines = String(v('body')).split('\n').length;
  if (e.channel) {   /* a reply on LinkedIn, X, Instagram or WhatsApp: only its text; it goes into the conversation */
    const name = { linkedin: 'LinkedIn', whatsapp: 'WhatsApp', x: 'X', instagram: 'Instagram' }[e.channel] || e.channel;
    const st = e.sent ? `In the outbox since ${esc(hour(e.sent))}: the desktop app sends it at its next look.` : e.drafted ? `Kept as the conversation's draft at ${esc(hour(e.drafted))}.` : '';
    return `<div class="block email ${e.sent ? 'asked' : ''}" role="group" aria-label="A ${esc(name)} message ${esc(m.who)} wrote" data-block="${esc(bkey(t, m))}" data-em="${k}" data-ekey="${esc(key)}">
      <div class="lab">${esc(name)} message${e.with ? ` to ${esc(e.with)}` : ''}${ed || e.edited ? ' · edited' : ''}</div>
      <textarea data-ef="body" rows="${Math.min(30, lines + 1)}" ${off} aria-label="The message's text">${esc(v('body'))}</textarea>
      <div class="inline">${e.sent ? '' : `<button type="button" class="pill" data-emgo="draft">Save as draft</button><button type="button" class="pill yes" data-emgo="send">${emSendLabel(key)}</button>`}
        ${(ed || e.edited) && !e.sent ? '<button type="button" class="pill" data-emundo>Undo my changes</button>' : ''}<span class="mu emstate">${st}</span></div></div>`;
  }
  return `<div class="block email ${e.sent ? 'asked' : ''}" role="group" aria-label="An email ${esc(m.who)} wrote" data-block="${esc(bkey(t, m))}" data-em="${k}" data-ekey="${esc(key)}">
    <div class="lab">Email${ed || e.edited ? ' · edited' : ''}</div>
    <label class="emrow"><span>From</span><select data-ef="account" ${off}>${emBoxes(null, e, ed)}</select></label>
    ${row('to', 'To')}${row('cc', 'Cc')}${e.bcc && e.bcc.length || (ed && ed.bcc) ? row('bcc', 'Bcc') : ''}
    <label class="emrow"><span>Subject</span><input data-ef="subject" value="${esc(v('subject'))}" ${off}></label>
    ${e.sent ? '' : emBar()}
    <div class="emed" data-ef="body" role="textbox" aria-multiline="true" ${e.sent ? '' : 'contenteditable="true"'} aria-label="The email's text">${emHtml(v('body'))}</div>
    ${emFiles(e, ed)}<div class="emwarn emsays" role="status">${e.sent ? '' : esc(emWarn(v('body'), emAttach(e, ed)))}</div>
    <div class="inline">${e.sent ? '' : `<button type="button" class="pill" data-emgo="draft">${e.drafted ? 'Save the draft again' : 'Save as draft'}</button><button type="button" class="pill yes" data-emgo="send">${emSendLabel(key)}</button><button type="button" class="pill" data-emlater>${e.scheduled ? 'Change the time' : 'Later…'}</button>${e.scheduled ? '<button type="button" class="pill" data-emgo="unlater">Cancel the send</button>' : ''}`}
      ${(ed || e.edited) && !e.sent ? '<button type="button" class="pill" data-emundo title="Back to the text as it was written">Undo my changes</button>' : ''}<span class="mu emstate">${state}</span></div></div>`;
}
/* The style bar: each button writes a little Markdown around the selection (swim/richtext.py makes it HTML when the mail goes). */
const EMBAR = [['bold', '<b>B</b>', 'Bold (Ctrl+B)'], ['italic', '<i>I</i>', 'Italic (Ctrl+I)'], ['link', 'Link', 'Link (Ctrl+K)'], ['ul', '• List', 'Bulleted list'], ['ol', '1. List', 'Numbered list']];
const emBar = () => `<div class="embar" role="toolbar" aria-label="Style">${EMBAR.map(([k, l, t]) => `<button type="button" class="pill" data-emfmt="${k}" title="${t}">${l}</button>`).join('')}</div>`;
/* The text is kept as Markdown (what the server turns into HTML), and shown and edited as the style it makes. */
function emHtml(md) {
  const inl = (t) => esc(t).replace(/\[([^\]\n]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2">$1</a>').replace(/\*\*([^*\n]+)\*\*/g, '<b>$1</b>').replace(/(^|[^\w*])\*([^*\s][^*\n]*)\*(?![\w*])/g, '$1<i>$2</i>');
  const out = []; let list = '';
  for (const l of String(md).split('\n')) {
    const im = EMIMG.exec(l);
    if (im) {   /* an image on its own line: drawn, and kept as one piece the text cannot type into */
      if (list) { out.push(`</${list}>`); list = ''; }
      out.push(`<div class="emimg" contenteditable="false" data-src="${esc(im[2].trim())}" data-alt="${esc(im[1])}"><img src="${esc(emFile(im[2].trim()))}" alt="${esc(im[1])}"></div>`);
      continue;
    }
    const m = /^([-*]|\d+\.) (.*)/.exec(l), k = m ? (/\d/.test(m[1]) ? 'ol' : 'ul') : '';
    if (list && list !== k) { out.push(`</${list}>`); list = ''; }
    if (k) { if (!list) { list = k; out.push(`<${k}>`); } out.push(`<li>${inl(m[2])}</li>`); } else out.push(l.trim() ? `<div>${inl(l)}</div>` : '<div><br></div>');
  }
  if (list) out.push(`</${list}>`);
  return out.join('');
}
function emMd(root) {
  const inl = (n) => [...n.childNodes].map((c) => {
    if (c.nodeType === 3) return c.textContent.replace(/ /g, ' ');
    if (c.nodeType !== 1) return '';
    const t = c.tagName, x = inl(c);
    if (t === 'BR') return c.parentNode.childNodes.length === 1 ? '' : '\n';
    if (!x.trim()) return x;
    if (t === 'B' || t === 'STRONG') return `**${x}**`;
    if (t === 'I' || t === 'EM') return `*${x}*`;
    if (t === 'A' && /^https?:/.test(c.getAttribute('href') || '')) return `[${x}](${c.getAttribute('href')})`;
    return x;
  }).join('');
  const lines = []; let run = '';
  const end = () => { if (run) lines.push(run); run = ''; };
  for (const c of root.childNodes) {
    if (c.nodeType === 1 && c.classList.contains('emimg')) { end(); lines.push(`![${c.dataset.alt || ''}](${c.dataset.src})`); }
    else if (c.nodeType === 1 && (c.tagName === 'UL' || c.tagName === 'OL')) { end(); [...c.children].forEach((li, i) => lines.push(`${c.tagName === 'UL' ? '-' : `${i + 1}.`} ${inl(li)}`)); }
    else if (c.nodeType === 1 && /^(DIV|P)$/.test(c.tagName)) { end(); lines.push(...inl(c).split('\n')); }
    else run += c.nodeType === 3 ? c.textContent : c.tagName === 'BR' ? '' : inl({ childNodes: [c] });
  }
  end();
  return lines.join('\n');
}
function emFormat(ed, how) {
  ed.focus();
  if (how === 'link') { const url = prompt('Link address', 'https://'); if (url && url !== 'https://') document.execCommand('createLink', false, url); return; }
  document.execCommand({ bold: 'bold', italic: 'italic', ul: 'insertUnorderedList', ol: 'insertOrderedList' }[how]);
}
const emWhen = (at) => new Date(at).toLocaleString([], { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' });
const emLocal = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
/* The Later window: a time to pick (the agent's `later:` line is filled in), and Schedule keeps the card as it is. */
function emLater(send, suggested) {
  const at = (days, h) => { const d = new Date(); d.setDate(d.getDate() + days); d.setHours(h, 0, 0, 0); return emLocal(d); };
  const mon = (7 - new Date().getDay() + 1) % 7 || 7;
  const box = overlay('latermodal');
  box.innerHTML = `<form class="mailsheet small" role="dialog" aria-modal="true" aria-labelledby="emlt"><h2 id="emlt">Send later</h2>
    ${suggested ? `<p class="mu">Suggested from your message: ${esc(emWhen(suggested))}.</p>` : ''}
    <div class="inline"><button type="button" class="pill" data-q="${at(0, new Date().getHours() + 1)}">In an hour</button><button type="button" class="pill" data-q="${at(1, 8)}">Tomorrow 8:00</button><button type="button" class="pill" data-q="${at(mon, 8)}">Monday 8:00</button></div>
    <label class="emrow"><span>When</span><input type="datetime-local" required value="${esc(suggested || at(1, 8))}"></label>
    <div class="inline"><button class="pill yes" type="submit">Schedule</button><button type="button" id="emltno">Cancel</button><span class="mu mailerr"></span></div></form>`;
  const close = () => { box.remove(); document.removeEventListener('keydown', key, true); };
  const key = (e) => { if (e.key === 'Escape') { e.preventDefault(); close(); } };
  document.addEventListener('keydown', key, true);
  box.onclick = (e) => { if (e.target === box) close(); };
  box.querySelector('#emltno').onclick = close;
  const input = box.querySelector('input');
  box.querySelectorAll('[data-q]').forEach((b) => { b.onclick = () => { input.value = b.dataset.q; }; });
  box.querySelector('form').onsubmit = (e) => {
    e.preventDefault();
    guard(async () => {
      const err = box.querySelector('.mailerr');
      try { await send(input.value); close(); } catch (x) { err.textContent = x.message; }
    });
  };
  input.focus();
}
const emCard = (el) => el.closest('.block.email');
const emFields = (card) => Object.fromEntries([...card.querySelectorAll('[data-ef]')].map((x) => [x.dataset.ef, x.matches('.emed') ? emMd(x) : x.matches('.ematt') ? JSON.parse(x.dataset.refs) : x.value]));
/* What the owner types is kept as they type it: in the browser at once, on the message a moment after the last key
   (or when the card loses focus). The browser's copy goes once the message holds the same, so the card then draws
   from the message; a key typed while it was saving keeps it, and is saved next. */
const EMSEND = {};   /* each card's Send counting down: {left, timer, path, message, item, fields} */
const emSendLabel = (key) => EMSEND[key] ? `Sending in ${EMSEND[key].left}s · Cancel` : 'Send';
const emCardOf = (key) => [...document.querySelectorAll('.block.email')].find((c) => c.dataset.ekey === key);
const EMWAIT = {};   /* each card's save to come: {timer, path, message, item} */
function emSave(key) {
  const w = EMWAIT[key];
  if (!w) return;
  clearTimeout(w.timer); delete EMWAIT[key];
  const f = emEdit(key);
  if (!f) return;
  api(w.path + '/emails', 'POST', { message: w.message, item: w.item, do: 'edit', ...f }).then(() => {
    if (localStorage.getItem(key) === JSON.stringify(f)) localStorage.removeItem(key);
  }).catch(() => {});   /* gone meanwhile, or refused: the browser keeps it, as before */
}
function emSoon(card, now) {
  const key = card.dataset.ekey, w = EMWAIT[key] || (EMWAIT[key] = { path: bpath(), message: +card.dataset.block.split(':').pop(), item: +card.dataset.em });
  clearTimeout(w.timer);
  if (now) return emSave(key);
  w.timer = setTimeout(() => emSave(key), 800);
}
document.addEventListener('input', (e) => {
  const card = e.target.closest('.block.email [data-ef]') && emCard(e.target);
  if (!card) return;
  const f = emFields(card);
  localStorage.setItem(card.dataset.ekey, JSON.stringify(f));
  emSoon(card);
  const says = card.querySelector('.emsays');
  if (says) says.textContent = emWarn(f.body || '', f.attach || []);
  const lab = card.querySelector('.lab');
  if (lab && !lab.textContent.includes('edited')) lab.textContent = lab.textContent + ' · edited';
});
document.addEventListener('focusout', (e) => {
  const card = e.target.closest && e.target.closest('.block.email');
  if (card && EMWAIT[card.dataset.ekey] && !card.contains(e.relatedTarget)) emSoon(card, true);
});
document.addEventListener('keydown', (e) => {
  const ta = e.target.matches && e.target.matches('.block.email .emed') && e.target;
  const how = ta && (e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && { b: 'bold', i: 'italic', k: 'link' }[e.key.toLowerCase()];
  if (!how) return;
  e.preventDefault(); emFormat(ta, how); ta.dispatchEvent(new Event('input', { bubbles: true }));
});
document.addEventListener('change', (e) => { if (e.target.matches('.block.email select[data-ef]')) e.target.dispatchEvent(new Event('input', { bubbles: true })); });
document.addEventListener('click', (e) => {
  const rm = e.target.closest('.block.email [data-emrm]');
  if (rm) {   /* a file taken off: the list keeps the others, saved as any edit */
    const box = rm.closest('.ematt'), chip = rm.closest('.emchip');
    box.dataset.refs = JSON.stringify(JSON.parse(box.dataset.refs).filter((r) => r !== chip.dataset.ref));
    chip.remove();
    box.dispatchEvent(new Event('input', { bubbles: true }));
    return;
  }
  const f = e.target.closest('[data-emfmt]');
  if (f) { const ed = emCard(f).querySelector('.emed'); if (ed && ed.isContentEditable) { emFormat(ed, f.dataset.emfmt); ed.dispatchEvent(new Event('input', { bubbles: true })); } return; }
  const x = e.target.closest('[data-emgo], [data-emundo], [data-emlater]');
  if (!x || x.disabled) return;
  const card = emCard(x), t = S.thread, m = t && t.messages.find((y) => `${t.id}:${y.id}` === card.dataset.block);
  if (!m) return;
  if (x.matches('[data-emlater]')) { const em = m.emails[+card.dataset.em]; return emLater(async (at) => {
    await api(bpath() + '/emails', 'POST', { message: m.id, item: +card.dataset.em, do: 'later', at, ...emFields(card) });
    localStorage.removeItem(card.dataset.ekey); S.last = ''; await thread(false);
  }, em.scheduled || em.later || ''); }
  if (EMWAIT[card.dataset.ekey]) { clearTimeout(EMWAIT[card.dataset.ekey].timer); delete EMWAIT[card.dataset.ekey]; }   /* what it does takes the fields itself */
  if (x.matches('[data-emundo]')) return guard(async () => {
    localStorage.removeItem(card.dataset.ekey);
    try { await api(bpath() + '/emails', 'POST', { message: m.id, item: +card.dataset.em, do: 'undo' }); } finally { S.last = ''; await thread(false); }
  });
  const send = x.dataset.emgo === 'send', how = x.dataset.emgo, key = card.dataset.ekey;
  /* Send counts down 10 seconds: it goes out of this computer, and a click on it again cancels. The count is kept by the
     card's key, not on the button: the card may be drawn again meanwhile (the thread changed), and it still goes. */
  if (send) {
    if (EMSEND[key]) { clearInterval(EMSEND[key].timer); delete EMSEND[key]; x.textContent = emSendLabel(key); return; }
    const w = EMSEND[key] = { left: 10, path: bpath(), message: m.id, item: +card.dataset.em, fields: emFields(card) };
    x.textContent = emSendLabel(key);
    w.timer = setInterval(() => {
      const c = emCardOf(key);
      if (c) w.fields = emFields(c);   /* the owner's last word, from the card on screen */
      if (--w.left > 0) { const b = c && c.querySelector('[data-emgo="send"]'); if (b) b.textContent = emSendLabel(key); return; }
      clearInterval(w.timer); delete EMSEND[key];
      go(w);
    }, 1000);
    return;
  }
  go({ path: bpath(), message: m.id, item: +card.dataset.em, fields: emFields(card) });
  function go(w) {
  const on = () => emCardOf(key);   /* the card as drawn now, if it is on screen */
  const state = (c, text) => { const s = c && c.querySelector('.emstate'); if (s) s.textContent = text; };
  guard(async () => {
    const c = on();
    if (c) { c.querySelectorAll('button, input, select, textarea').forEach((b) => { b.disabled = true; }); c.querySelectorAll('.emed').forEach((b) => { b.contentEditable = 'false'; }); }
    state(c, send ? 'Sending…' : how === 'unlater' ? 'Cancelling…' : 'Saving the draft…');
    try {
      await api(w.path + '/emails', 'POST', { message: w.message, item: w.item, do: how, ...w.fields });
      localStorage.removeItem(key);
    } finally {
      S.last = ''; await thread(false);
      const d = on();
      if (d) {   /* refused: the card was not drawn again, and is the owner's again */
        d.querySelectorAll('button, input, select, textarea').forEach((b) => { b.disabled = false; }); d.querySelectorAll('.emed').forEach((b) => { b.contentEditable = 'true'; });
        state(d, '');
      }
    }
  });
  }
});
/* A paste into the text goes in as plain text: the style is the owner's to give with the bar. */
document.addEventListener('paste', (e) => {
  if (!e.target.matches || !e.target.matches('.block.email .emed')) return;
  e.preventDefault();
  document.execCommand('insertText', false, e.clipboardData.getData('text/plain'));
});
