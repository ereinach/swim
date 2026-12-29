'use strict';
/* The writer: mail written in Swim as in Gmail (mailwrite.py). One component for a reply, reply all, forward or a draft
   opened again on a conversation's page, and for a new email (Cmd+M, newmail.js).

   - Rich text as it reads: the text is the editor (contenteditable), kept as HTML; Cmd+B, I, U, K, a bar for lists,
     quote and headings. What is pasted keeps its simple formatting and nothing else (`mwClean`), and the server cleans it
     again before it goes (richtext.clean): HTML, not Markdown, since underline, quotes and headings have no Markdown the
     mailboxes read, and the browser edits HTML itself.
   - The mailbox's signature under the text, as Gmail shows it (Gmail's own, or the one written in Preferences for an
     Outlook mailbox), taken off for one mail with its ×; the server adds it at send, so it is never doubled.
   - Files: attached, dropped, an image pasted in place (uploaded at once, sent by its ref); what a mailbox takes said first.
   - To, Cc and Bcc as chips, suggested from who the owner wrote to and People (loaded once per workspace, filtered here).
   - Send counts down ten seconds, "Sending in 10s · Undo"; Cmd+Enter sends. A reply is kept in the mailbox's drafts as it
     is typed, a save a moment after the typing stops (`mwKeeper`), as before.
   - The conversation quoted under a reply, folded behind "•••", sent with it.
   - AI, on the owner's click, one Haiku step each: a selection shows a bar (Improve, Shorter, More formal, More friendly,
     Fix spelling, Translate, or an instruction), and the passage is replaced in place, Undo (Cmd+Z) puts it back; "Draft
     a reply" writes a reply into the writer, from a line of what to say. The reply H2H prepared waits in the writer.
   The helpers that need no page come first, tested in tests/desktop/mailwriter.test.js. */

const MW_KEEP = new Set(['B', 'STRONG', 'I', 'EM', 'U', 'S', 'A', 'UL', 'OL', 'LI', 'BLOCKQUOTE', 'H1', 'H2', 'H3', 'P', 'DIV', 'BR', 'IMG']);
const MW_DROP = new Set(['SCRIPT', 'STYLE', 'HEAD', 'TITLE', 'TEMPLATE', 'IFRAME', 'OBJECT', 'NOSCRIPT', 'SVG', 'MATH', 'XML']);
const MW_MAX = 25 * 1024 * 1024;   /* what a mailbox takes in one message, files encoded in (base64: 4/3 of their size) */
const mwEsc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const mwAttr = (tag, name) => { const m = tag.match(new RegExp(`\\s${name}\\s*=\\s*("([^"]*)"|'([^']*)'|([^\\s>]+))`, 'i')); return m ? (m[2] ?? m[3] ?? m[4] ?? '') : ''; };
const mwUnesc = (s) => String(s).replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
/* HTML pasted or loaded, with only what an email may carry: a few tags, a link's address, an image by its upload's ref.
   Comments, scripts and styles go with their content; any other tag goes, its text kept. */
function mwClean(html) {
  const out = [], open = [];
  let skip = 0;
  const src = String(html || '').replace(/<!--[\s\S]*?-->/g, '').replace(/<\?[\s\S]*?\?>/g, '');
  const re = /<(\/?)([a-zA-Z][a-zA-Z0-9:-]*)((?:[^>"']|"[^"]*"|'[^']*')*)>|([^<]+)|</g;
  let m;
  while ((m = re.exec(src))) {
    if (m[4] !== undefined || m[0] === '<') { if (!skip) out.push(m[0] === '<' ? '&lt;' : m[4].replace(/>/g, '&gt;')); continue; }
    const end = !!m[1], tag = m[2].toUpperCase(), rest = m[3] || '';
    if (MW_DROP.has(tag)) { if (end) skip = Math.max(0, skip - 1); else if (!/\/\s*$/.test(rest)) skip++; continue; }
    if (skip || !MW_KEEP.has(tag)) continue;
    const t = tag === 'STRONG' ? 'b' : tag === 'EM' ? 'i' : tag.toLowerCase();
    if (end) {
      const at = open.lastIndexOf(t);
      if (at < 0) continue;
      while (open.length > at) out.push(`</${open.pop()}>`);
      continue;
    }
    if (t === 'br') { out.push('<br>'); continue; }
    if (t === 'img') {
      const ref = mwUnesc(mwAttr(rest, 'data-ref'));
      if (/^(uploads|knowledge)\/[^\s"'<>]+$/.test(ref)) out.push(`<img data-ref="${mwEsc(ref)}" alt="${mwEsc(mwUnesc(mwAttr(rest, 'alt')))}" src="${mwEsc(mwUnesc(mwAttr(rest, 'src')).startsWith('/api/') ? mwUnesc(mwAttr(rest, 'src')) : '')}">`);
      continue;
    }
    if (t === 'a') {
      const href = mwUnesc(mwAttr(rest, 'href')).trim();
      if (!/^(https?:|mailto:)/i.test(href)) continue;
      out.push(`<a href="${mwEsc(href)}">`);
    } else out.push(`<${t}>`);
    open.push(t);
  }
  while (open.length) out.push(`</${open.pop()}>`);
  return out.join('');
}
/* Addresses as written ("Jane <j@x.com>, k@y.com; …"), one {name, address} each; a word with no @ is left out. */
function mwAddrs(s) {
  const parts = String(s || '').match(/("[^"]*"|<[^>]*>|[^,;\n"<])+/g) || [];   /* a comma inside quotes or <…> does not cut */
  return parts.map((x) => x.trim()).filter(Boolean).map((x) => {
    const m = x.match(/^"?([^"<]*?)"?\s*<([^>]+)>$/);
    return m ? { name: m[1].trim(), address: m[2].trim() } : { name: '', address: x.replace(/^mailto:/i, '') };
  }).filter((x) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(x.address));
}
const mwAddr = (x) => (x.name ? `${x.name.replace(/[<>",]/g, '')} <${x.address}>` : x.address);
const mwFold = (s) => String(s || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase();
/* The suggestions for what is typed: a word of the name or the start of the address, the latest written to first
   (the list comes sorted so), the ones already on the mail left out. */
function mwRank(list, q, taken = [], most = 8) {
  const words = mwFold(q).split(/[\s,;<>"]+/).filter(Boolean);
  if (!words.length) return [];
  const have = new Set(taken.map((a) => String(a).toLowerCase()));
  const out = [];
  for (const c of list) {
    if (have.has(c.address)) continue;
    const hay = ' ' + mwFold(`${c.name} ${c.address.replace(/[@.]/g, ' ')}`), addr = mwFold(c.address);
    if (words.every((w) => hay.includes(' ' + w) || addr.startsWith(w))) out.push(c);
    if (out.length >= most) break;
  }
  return out;
}
/* The text speaks of a file ("please find attached", "ci-joint") and none goes with it: said under the text, and asked
   once more at Send, as Gmail does. The quoted message and the signature are not read: only what the owner wrote. */
const MW_FILE_WORDS = /\b(attach(ed|ing|ment|ments)?|enclosed|see the file|ci[- ]joint(e|s|es)?|pi[eè]ces? jointes?|en pj|fichier joint|je (vous |te )?joins)\b/i;
function mwForgot(text, files) {
  return !files.length && MW_FILE_WORDS.test(String(text || '')) ? 'You wrote about an attached file, and none is attached.' : '';
}
/* A suggestion's text with the typed words in bold, accents and case aside. */
function mwMark(text, q) {
  const s = String(text || ''), fold = mwFold(s), words = mwFold(q).split(/[\s,;<>"]+/).filter(Boolean), on = new Array(s.length).fill(false);
  if (fold.length === s.length) for (const w of words) for (let i = fold.indexOf(w); i >= 0; i = fold.indexOf(w, i + w.length)) on.fill(true, i, i + w.length);
  let out = '', run = '', was = false;
  const flush = () => { if (run) out += was ? `<mark>${mwEsc(run)}</mark>` : mwEsc(run); run = ''; };
  for (let i = 0; i < s.length; i++) { if (on[i] !== was) { flush(); was = on[i]; } run += s[i]; }
  flush();
  return out;
}
/* What the mailbox would refuse, said before Send: files over 25 MB once encoded. */
function mwTooBig(files) {
  const total = files.reduce((n, f) => n + (f.size || 0), 0) * 4 / 3;
  return total >= MW_MAX ? `These files come to about ${Math.round(total / 1048576)} MB once sent, more than the 25 MB a mailbox takes: leave one out, or share it by a link.` : '';
}
/* A step's plain text as HTML for the editor: a line break per line, a blank line between paragraphs. */
const mwHtmlOf = (text) => String(text || '').trim().split(/\n/).map((l) => mwEsc(l)).join('<br>');
const mwHasText = (html) => /\S/.test(String(html || '').replace(/<img[^>]*>/gi, 'x').replace(/<[^>]+>/g, '').replace(/&nbsp;/g, ' '));
/* The AI bar's actions: its label, and the instruction the step is given */
const MW_ACTS = [
  ['Improve', 'Improve this passage: clearer and better written, the same meaning and length.'],
  ['Shorter', 'Make this passage shorter, keeping what matters.'],
  ['More formal', 'Make this passage more formal and polite.'],
  ['More friendly', 'Make this passage warmer and more friendly.'],
  ['Fix spelling', 'Fix the spelling, grammar and punctuation only; change nothing else.'],
];

/* ------------------------------------------------------------------ the page */

const MW = { contacts: {}, boxes: {} };   /* per workspace, asked once per page load: who to write to, the mailboxes */
const mwContacts = (wid) => (MW.contacts[wid] ||= api(`/ws/${wid}/writer/contacts`).then((x) => x.contacts || []).catch(() => { delete MW.contacts[wid]; return []; }));
const mwBoxes = (wid) => (MW.boxes[wid] ||= api(`/ws/${wid}/writer/boxes`).catch(() => { delete MW.boxes[wid]; return []; }));

/* One field of addresses: chips, and a text box whose words are suggested from the list. */
function mwChips(row, wid, change) {
  const box = row.querySelector('.mwbox'), input = row.querySelector('input'), sug = row.querySelector('.mwsug');
  let list = [], items = [], at = 0, shown = [];
  const draw = () => {
    box.querySelectorAll('.mwchip').forEach((c) => c.remove());
    list.forEach((x, i) => input.insertAdjacentHTML('beforebegin', `<span class="mwchip" title="${mwEsc(x.address)}">${mwEsc(x.name || x.address)}<button type="button" data-rm="${i}" aria-label="Take ${mwEsc(x.address)} off">×</button></span>`));
  };
  const add = (xs) => { for (const x of xs) if (!list.some((y) => y.address.toLowerCase() === x.address.toLowerCase())) list.push(x); draw(); change(); };
  const commit = () => { const got = mwAddrs(input.value); if (got.length) { add(got); input.value = ''; } hide(); };
  const hide = () => { sug.hidden = true; shown = []; };
  const suggest = async () => {
    items = await mwContacts(wid);
    shown = mwRank(items, input.value, list.map((x) => x.address));
    at = 0;
    const q = input.value;
    sug.innerHTML = shown.map((c, i) => `<button type="button" class="${i === at ? 'on' : ''}" data-pick="${i}">${typeof mailFace === 'function' ? mailFace(c, 24) : ''}<span class="mwsugtext"><b>${mwMark(c.name || c.address, q)}</b>${c.name ? `<span class="mu">${mwMark(c.address, q)}</span>` : ''}</span></button>`).join('')
      + (shown.length ? '<div class="mwsughint mu">↑↓ to choose · Enter or Tab to add</div>' : '');
    sug.hidden = !shown.length;
    if (shown.length && typeof mailFaces === 'function') mailFaces(sug);
  };
  input.addEventListener('focus', () => mwContacts(wid));
  input.addEventListener('input', () => { if (/[,;]\s*$/.test(input.value)) commit(); else suggest(); });
  input.addEventListener('keydown', (e) => {
    if (!sug.hidden && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      e.preventDefault(); at = (at + (e.key === 'ArrowDown' ? 1 : shown.length - 1)) % shown.length;
      sug.querySelectorAll('button').forEach((b, i) => { b.classList.toggle('on', i === at); if (i === at) b.scrollIntoView({ block: 'nearest' }); });
    } else if ((e.key === 'Enter' || e.key === 'Tab') && !sug.hidden && shown[at]) {
      e.preventDefault(); add([shown[at]]); input.value = ''; hide();
    } else if ((e.key === 'Enter' || e.key === 'Tab') && input.value.trim()) {
      if (e.key === 'Enter') e.preventDefault();
      commit();
    } else if (e.key === 'Backspace' && !input.value && list.length) { list.pop(); draw(); change(); }
    else if (e.key === 'Escape' && !sug.hidden) { e.stopPropagation(); hide(); }
  });
  input.addEventListener('blur', () => setTimeout(() => { if (document.activeElement !== input) commit(); }, 150));
  input.addEventListener('paste', (e) => { const t = e.clipboardData?.getData('text') || ''; if (mwAddrs(t).length) { e.preventDefault(); add(mwAddrs(t)); } });
  sug.addEventListener('mousedown', (e) => { const b = e.target.closest('[data-pick]'); if (b) { e.preventDefault(); add([shown[+b.dataset.pick]]); input.value = ''; hide(); } });
  box.addEventListener('click', (e) => { const rm = e.target.closest('[data-rm]'); if (rm) { list.splice(+rm.dataset.rm, 1); draw(); change(); } else input.focus(); });
  return {
    get: () => [...list.map(mwAddr), ...mwAddrs(input.value).map(mwAddr)],
    set: (xs) => { list = mwAddrs((xs || []).join(', ')); draw(); },
  };
}

/* A writer in `host`. o: wid, ck (the conversation; none for a new email), mode (reply, all, forward, draft, new),
   to, cc, bcc (lists), html, account (the mailbox it goes from), quote ({who, when, html}: the message a reply answers),
   subject (a new email's), extra ([{label, act}]: buttons beside Send), send (fields => promise: once the countdown
   ends), input (on every change), prepared (an H2H card it opens with). Returns its fields and a few controls. */
function mailWriter(host, o) {
  const wid = o.wid, rid = 'mw' + Math.random().toString(36).slice(2, 8), isNew = o.mode === 'new';
  const row = (f, label, hid) => `<div class="mwrow" data-row="${f}" ${hid ? 'hidden' : ''}><label for="${rid}${f}">${label}</label><div class="mwbox"><input id="${rid}${f}" autocomplete="off" spellcheck="false"></div><div class="mwsug" hidden></div>${f === 'to' ? `<span class="mwccs"><button type="button" data-show="cc">Cc</button><button type="button" data-show="bcc">Bcc</button></span>` : ''}</div>`;
  host.innerHTML = `<div class="mw">
    ${isNew ? `<div class="mwrow"><label for="${rid}from">From</label><select id="${rid}from" data-from><option value="">…</option></select></div>` : `<div class="mwrow mwfromline" hidden><span>From</span><span class="mu" data-fromtext></span></div>`}
    ${row('to', 'To')}${row('cc', 'Cc', !(o.cc || []).length)}${row('bcc', 'Bcc', !(o.bcc || []).length)}
    ${isNew ? `<div class="mwrow"><label for="${rid}subj">Subject</label><input id="${rid}subj" data-subject autocomplete="off"></div>` : ''}
    <div class="mwbar" role="toolbar" aria-label="Style">
      <button type="button" data-fmt="bold" title="Bold (⌘B)"><b>B</b></button><button type="button" data-fmt="italic" title="Italic (⌘I)"><i>I</i></button><button type="button" data-fmt="underline" title="Underline (⌘U)"><u>U</u></button>
      <button type="button" data-fmt="link" title="Link (⌘K)">Link</button><span class="mwsep"></span>
      <button type="button" data-fmt="insertUnorderedList" title="Bulleted list">• List</button><button type="button" data-fmt="insertOrderedList" title="Numbered list">1. List</button>
      <button type="button" data-fmt="quote" title="Quote">“ ”</button><button type="button" data-fmt="heading" title="Heading">H</button><button type="button" data-fmt="clear" title="Plain text">Tx</button><span class="mwsep"></span>
      <button type="button" data-attach title="Attach a file" ${o.mode === 'forward' ? 'hidden' : ''}>Attach</button>
      ${o.ck && o.mode !== 'forward' ? '<button type="button" data-ai-draft class="mwai" title="Write a reply for you to edit (one Haiku step)">✦ Draft a reply</button>' : ''}
    </div>
    <div class="mwdraftask" hidden><input placeholder="What should it say? (optional: “yes, Tuesday works”)" aria-label="What the reply should say"><button type="button" class="pill" data-ai-go>Draft</button><button type="button" data-ai-no>Cancel</button></div>
    <div class="mwed" contenteditable="true" role="textbox" aria-multiline="true" aria-label="Message" data-placeholder="${o.mode === 'forward' ? 'Add a note (optional)' : 'Write here'}"></div>
    <div class="mwsig" hidden><div class="mwsigtext"></div><button type="button" class="icon" data-nosig title="No signature on this mail" aria-label="No signature on this mail">×</button></div>
    <button type="button" class="mwsigback" data-sigback hidden>Add the signature</button>
    ${o.quote ? `<button type="button" class="mwmore" data-more title="Show the quoted text" aria-label="Show the quoted text">•••</button>
      <div class="mwquote" hidden><div class="mu">On ${mwEsc(o.quote.when)}, ${mwEsc(o.quote.who)} wrote:</div><blockquote>${o.quote.html}</blockquote><button type="button" data-noquote>Leave it out</button></div>` : ''}
    <div class="mwfiles"></div><div class="mwwarn" role="status"></div>
    <div class="mwfoot"><button type="button" class="pill yes" data-send title="Send (⌘Enter)">Send</button>${(o.extra || []).map((b, i) => `<button type="button" class="pill" data-extra="${i}">${mwEsc(b.label)}</button>`).join('')}<span class="mu mailerr"></span></div>
    <input type="file" multiple hidden data-pick>
  </div>`;
  const el = host.querySelector('.mw'), ed = el.querySelector('.mwed'), note = el.querySelector('.mailerr'), warn = el.querySelector('.mwwarn');
  const changed = () => { warn.textContent = mwTooBig(files) || (o.mode !== 'forward' ? mwForgot(ed.innerText, files) : ''); asked = false; o.input?.(); };
  const chips = { to: mwChips(el.querySelector('[data-row=to]'), wid, changed), cc: mwChips(el.querySelector('[data-row=cc]'), wid, changed), bcc: mwChips(el.querySelector('[data-row=bcc]'), wid, changed) };
  chips.to.set(o.to); chips.cc.set(o.cc); chips.bcc.set(o.bcc);
  ed.innerHTML = mwClean(o.html || '');
  if (isNew) el.querySelector('[data-subject]').value = o.subject || '';
  let sig = o.sig !== false, quote = o.quote ? o.quote.keep !== false : false, account = o.account || '', boxes = [];
  const files = [];   /* {ref, name, size} once uploaded; {name, size} while it uploads */
  let asked = false;   /* Send was held once for a file the text speaks of */

  /* the mailbox: its address and its signature, asked once per workspace */
  const showSig = () => {
    const b = boxes.find((x) => x.id === account) || (isNew ? boxes[0] : null);
    const s = el.querySelector('.mwsig');
    s.querySelector('.mwsigtext').innerHTML = b ? b.signature : '';
    s.hidden = !sig || !b || !b.signature;
    el.querySelector('[data-sigback]').hidden = sig || !b || !b.signature;
    if (!isNew && b?.from) { el.querySelector('.mwfromline').hidden = boxes.length < 2; el.querySelector('[data-fromtext]').textContent = b.from; }
  };
  mwBoxes(wid).then((got) => {
    boxes = got || [];
    if (isNew) {
      const sel = el.querySelector('[data-from]');
      sel.innerHTML = boxes.length ? boxes.map((b) => `<option value="${mwEsc(b.id)}">${mwEsc(b.from || (typeof emBoxName === 'function' ? emBoxName(b) : b.name))}</option>`).join('') : '<option value="">No mailbox ticked in this workspace</option>';
      if (account && boxes.some((b) => b.id === account)) sel.value = account; else account = sel.value;
      sel.onchange = () => { account = sel.value; showSig(); changed(); };
    }
    showSig();
  });
  el.querySelector('[data-nosig]').onclick = () => { sig = false; showSig(); changed(); };
  el.querySelector('[data-sigback]').onclick = () => { sig = true; showSig(); changed(); };
  el.querySelector('[data-more]')?.addEventListener('click', () => { const q = el.querySelector('.mwquote'); q.hidden = !q.hidden; });
  el.querySelector('[data-noquote]')?.addEventListener('click', () => { quote = false; el.querySelector('.mwquote').remove(); el.querySelector('[data-more]').remove(); changed(); });
  el.querySelectorAll('[data-show]').forEach((b) => { b.onclick = () => { const r = el.querySelector(`[data-row=${b.dataset.show}]`); r.hidden = false; r.querySelector('input').focus(); b.hidden = true; }; });
  if ((o.cc || []).length) el.querySelector('[data-show=cc]').hidden = true;
  if ((o.bcc || []).length) el.querySelector('[data-show=bcc]').hidden = true;

  /* style */
  const fmt = (how) => {
    ed.focus();
    if (how === 'link') {
      const url = prompt('Link address', 'https://');
      if (url && /^(https?:|mailto:)/i.test(url.trim())) document.execCommand(String(getSelection()).trim() ? 'createLink' : 'insertHTML', false, String(getSelection()).trim() ? url.trim() : `<a href="${mwEsc(url.trim())}">${mwEsc(url.trim())}</a>`);
    } else if (how === 'quote') document.execCommand('formatBlock', false, document.queryCommandValue('formatBlock') === 'blockquote' ? 'div' : 'blockquote');
    else if (how === 'heading') document.execCommand('formatBlock', false, /^h\d/.test(document.queryCommandValue('formatBlock')) ? 'div' : 'h3');
    else if (how === 'clear') { document.execCommand('removeFormat'); document.execCommand('formatBlock', false, 'div'); }
    else document.execCommand(how);
    changed();
  };
  el.querySelector('.mwbar').addEventListener('mousedown', (e) => { if (e.target.closest('[data-fmt]')) e.preventDefault(); });   /* the selection stays */
  el.querySelector('.mwbar').addEventListener('click', (e) => { const b = e.target.closest('[data-fmt]'); if (b) fmt(b.dataset.fmt); });
  ed.addEventListener('keydown', (e) => {
    const mod = e.metaKey || e.ctrlKey;
    if (mod && !e.shiftKey && !e.altKey) {
      const k = e.key.toLowerCase(), how = { b: 'bold', i: 'italic', u: 'underline', k: 'link' }[k];
      if (how) { e.preventDefault(); fmt(how); }
    }
  });
  el.addEventListener('keydown', (e) => { if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); sendBtn.click(); } });
  ed.addEventListener('input', changed);
  el.querySelector('[data-subject]')?.addEventListener('input', changed);

  /* files: attached, dropped, an image pasted in place */
  const drawFiles = () => {
    el.querySelector('.mwfiles').innerHTML = files.map((f, i) => `<span class="mwchip mwfile" ${f.ref ? `data-see="${i}" title="Look at ${mwEsc(f.name)}"` : ''}>${mwEsc(f.name)}<span class="mu">${f.ref ? (typeof emSize === 'function' ? emSize(f.size || 0) : `${Math.round((f.size || 0) / 1024)} KB`) : 'uploading…'}</span><button type="button" data-rmf="${i}" aria-label="Take ${mwEsc(f.name)} off">×</button></span>`).join('');
    changed();
  };
  const upload = async (file) => {
    const res = await fetch(`/api/ws/${wid}/uploads?name=${encodeURIComponent(file.name || 'pasted')}`, {
      method: 'POST', headers: { 'X-Swim': '1', 'Content-Type': file.type || 'application/octet-stream' }, body: file });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || res.statusText);
    return data;
  };
  const attach = async (list) => {
    for (const file of list) {
      const item = { name: file.name || 'pasted', size: file.size };
      files.push(item); drawFiles();
      try { const d = await upload(file); Object.assign(item, { ref: `uploads/${d.id}/${d.name}`, name: d.name, size: d.size }); }
      catch (x) { files.splice(files.indexOf(item), 1); note.textContent = `${item.name} could not be attached: ${x.message}`; }
      drawFiles();
    }
  };
  const inline = async (file) => {
    try {
      const d = await upload(file);
      ed.focus();
      document.execCommand('insertHTML', false, `<img data-ref="${mwEsc(`uploads/${d.id}/${d.name}`)}" alt="${mwEsc(d.name)}" src="/api/ws/${mwEsc(wid)}/uploads/${mwEsc(d.id)}">`);
      changed();
    } catch (x) { note.textContent = `The image could not be added: ${x.message}`; }
  };
  const pick = el.querySelector('[data-pick]');
  el.querySelector('[data-attach]').onclick = () => pick.click();
  pick.onchange = () => { attach([...pick.files]); pick.value = ''; };
  el.addEventListener('click', (e) => {
    const rm = e.target.closest('[data-rmf]'), see = e.target.closest('[data-see]');
    if (rm) { files.splice(+rm.dataset.rmf, 1); drawFiles(); }
    else if (see && typeof attOpen === 'function') {   /* a look at what goes with the mail, before it goes (attachments.js) */
      const list = files.filter((f) => f.ref).map((f) => { const src = `/api/ws/${wid}/uploads/${f.ref.split('/')[1]}`; return { id: src, name: f.name, title: f.name, size: f.size || 0, src }; });
      attOpen(list, Math.max(0, list.findIndex((f) => f.name === files[+see.dataset.see]?.name)));
    }
  });
  el.addEventListener('dragover', (e) => { if (e.dataTransfer?.types?.includes('Files')) e.preventDefault(); });
  el.addEventListener('drop', (e) => {
    if (!e.dataTransfer?.files?.length) return;
    e.preventDefault();
    if (o.mode === 'forward') { note.textContent = 'A forward carries no file from here: reply with it instead.'; return; }
    attach([...e.dataTransfer.files]);
  });
  ed.addEventListener('paste', (e) => {
    const got = [...(e.clipboardData?.files || [])];
    if (got.length) {
      e.preventDefault();
      if (o.mode === 'forward') return;
      got.forEach((f) => (/^image\//.test(f.type) ? inline(f) : attach([f])));
      return;
    }
    const h = e.clipboardData?.getData('text/html');
    if (h) { e.preventDefault(); document.execCommand('insertHTML', false, mwClean(h)); changed(); }
  });

  /* Send: ten seconds to change one's mind */
  const sendBtn = el.querySelector('[data-send]');
  let count = null;
  const stop = () => { clearInterval(count); count = null; sendBtn.textContent = 'Send'; };
  const fields = () => ({
    to: chips.to.get(), cc: chips.cc.get(), bcc: chips.bcc.get(), html: mwClean(ed.innerHTML), sig, quote, account,
    attach: files.filter((f) => f.ref).map((f) => f.ref), subject: el.querySelector('[data-subject]')?.value || '',
    prepared: o.prepared || null,
  });
  const ready = () => {
    if (files.some((f) => !f.ref)) return 'A file is still uploading: wait a moment.';
    if (mwTooBig(files)) return mwTooBig(files);
    if (!chips.to.get().length) return 'Say who it goes to.';
    if (o.mode !== 'forward' && !mwHasText(ed.innerHTML) && !files.length) return 'Write something first.';
    return '';
  };
  sendBtn.onclick = () => {
    if (count) { stop(); note.textContent = 'Not sent.'; return; }
    const why = ready();
    if (why) { note.textContent = why; return; }
    const forgot = o.mode !== 'forward' && !ed.querySelector('img') ? mwForgot(ed.innerText, files) : '';
    if (forgot && !asked) {   /* held once: attach it, or Send again to send as it is */
      asked = true; note.textContent = `${forgot} Attach it, or click Send again to send without.`;
      el.querySelector('[data-attach]')?.focus();
      return;
    }
    let left = 10;
    note.textContent = '';
    sendBtn.textContent = `Sending in ${left}s · Undo`;
    count = setInterval(async () => {
      if (!sendBtn.isConnected) return stop();
      if (--left > 0) { sendBtn.textContent = `Sending in ${left}s · Undo`; return; }
      stop();
      busy(true, 'Sending…');
      try { await o.send(fields()); } catch (x) { note.textContent = x.message; } finally { if (el.isConnected) busy(false); }
    }, 1000);
  };
  el.querySelectorAll('[data-extra]').forEach((b) => { b.onclick = () => o.extra[+b.dataset.extra].act(fields(), w); });
  const busy = (on, word = '') => { el.querySelectorAll('.mwfoot button').forEach((b) => { b.disabled = on; }); if (word) note.textContent = word; };

  /* AI: Draft a reply, and the bar on a selection */
  const ask = el.querySelector('.mwdraftask');
  el.querySelector('[data-ai-draft]')?.addEventListener('click', () => { ask.hidden = !ask.hidden; if (!ask.hidden) ask.querySelector('input').focus(); });
  ask.querySelector('[data-ai-no]').onclick = () => { ask.hidden = true; };
  const drafting = async () => {
    if (mwHasText(ed.innerHTML) && !confirm('Replace what you wrote with a drafted reply? Undo (⌘Z) brings it back.')) return;
    const b = ask.querySelector('[data-ai-go]');
    b.disabled = true; note.textContent = 'Drafting a reply…';
    try {
      const got = await api(`/ws/${wid}/writer/draft`, 'POST', { ck: o.ck, say: ask.querySelector('input').value });
      ed.focus();
      document.execCommand('selectAll');
      document.execCommand('insertHTML', false, mwClean(got.html || mwHtmlOf(got.text)));
      ask.hidden = true; ask.querySelector('input').value = '';
      note.textContent = 'Drafted for you: read it, change it, then send.';
      changed();
    } catch (x) { note.textContent = `No draft: ${x.message}`; } finally { b.disabled = false; }
  };
  ask.querySelector('[data-ai-go]').onclick = drafting;
  ask.querySelector('input').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); drafting(); } });
  mwSelAi(ed, { wid, ck: o.ck || '', changed, whole: () => ed.innerText });

  const w = {
    el, fields, busy, ed,
    note: (t) => { note.textContent = t; },
    focus: () => { if (!chips.to.get().length && o.mode !== 'reply' && o.mode !== 'all') el.querySelector('[data-row=to] input').focus(); else { ed.focus(); const r = document.createRange(); r.selectNodeContents(ed); r.collapse(true); const s = getSelection(); s.removeAllRanges(); s.addRange(r); } },
    clear: () => { ed.innerHTML = ''; files.length = 0; drawFiles(); },
    set: (f) => { if (f.to) chips.to.set(f.to); if (f.cc) chips.cc.set(f.cc); if (f.bcc) chips.bcc.set(f.bcc); if (f.html !== undefined) ed.innerHTML = mwClean(f.html); if (f.prepared !== undefined) o.prepared = f.prepared; changed(); },
  };
  return w;
}

/* The bar a selection shows, in a writer (contenteditable) or a chat's text box (a textarea): the passage rewritten as
   asked, in place; Undo puts it back (in the writer, ⌘Z as well). */
let MWSEL = null;   /* the bar on screen: one at a time; a click elsewhere takes it away */
document.addEventListener('mousedown', (e) => {
  if (MWSEL && !MWSEL.busy && !MWSEL.el.contains(e.target) && !MWSEL.target.contains(e.target)) { MWSEL.el.remove(); MWSEL = null; }
}, true);
function mwSelAi(target, ctx) {
  const area = target.tagName === 'TEXTAREA';
  const bar = () => {
    if (MWSEL && MWSEL.target === target) return MWSEL;
    MWSEL?.el.remove();
    const el = document.createElement('div');
    el.className = 'mwsel';
    el.setAttribute('role', 'toolbar'); el.setAttribute('aria-label', 'Rewrite the selection');
    el.innerHTML = `${MW_ACTS.map(([l], i) => `<button type="button" data-act="${i}">${mwEsc(l)}</button>`).join('')}<button type="button" data-tr>Translate…</button>
      <input placeholder="Or say what to change" aria-label="What to change"><button type="button" data-undo hidden>Undo</button><span class="mu" data-state></span>`;
    (target.closest('dialog') || document.body).appendChild(el);   /* in a sheet, inside it: a dialog is above the page */
    MWSEL = { el, target };
    el.addEventListener('mousedown', (e) => { if (!e.target.closest('input')) e.preventDefault(); });
    return MWSEL;
  };
  let range = null, span = null, before = null;
  const hide = () => { if (MWSEL && MWSEL.target === target && !MWSEL.el.contains(document.activeElement) && !MWSEL.busy) { MWSEL.el.remove(); MWSEL = null; } };
  const place = (b) => {
    let r;
    if (area) { const box = target.getBoundingClientRect(); r = { left: box.left + 8, top: box.top, bottom: box.top }; }
    else r = range.getBoundingClientRect();
    b.el.style.left = `${Math.max(8, Math.min(innerWidth - b.el.offsetWidth - 8, r.left))}px`;
    b.el.style.top = `${r.top > 60 ? r.top - b.el.offsetHeight - 8 : r.bottom + 8}px`;
  };
  const go = async (instruction) => {
    const b = MWSEL;
    if (!b || !instruction.trim()) return;
    const passage = area ? target.value.slice(span[0], span[1]) : range.toString();
    if (!passage.trim()) return;
    b.busy = true; b.el.querySelector('[data-state]').textContent = 'Rewriting…';
    b.el.querySelectorAll('button').forEach((x) => { x.disabled = true; });
    try {
      const got = await api(`/ws/${ctx.wid}/writer/rewrite`, 'POST', { ck: ctx.ck, passage, instruction, email: ctx.whole() });
      const text = String(got.text || '').trim();
      if (!text) throw new Error('the step gave nothing back');
      if (area) {
        before = target.value;
        target.setRangeText(text, span[0], span[1], 'select');
        span = [target.selectionStart, target.selectionEnd];
        target.dispatchEvent(new Event('input', { bubbles: true }));
      } else {
        target.focus();
        const s = getSelection(); s.removeAllRanges(); s.addRange(range);
        document.execCommand('insertHTML', false, mwHtmlOf(text));
      }
      ctx.changed?.();
      b.el.querySelector('[data-undo]').hidden = false;
      b.el.querySelector('[data-state]').textContent = 'Rewritten.';
    } catch (x) { b.el.querySelector('[data-state]').textContent = `Not rewritten: ${x.message}`; }
    finally { b.busy = false; b.el.querySelectorAll('button').forEach((x) => { x.disabled = false; }); }
  };
  const show = () => {
    if (area) {
      if (target.selectionStart === target.selectionEnd || document.activeElement !== target) return;
      span = [target.selectionStart, target.selectionEnd];
    } else {
      const s = getSelection();
      if (!s.rangeCount || s.isCollapsed || !target.contains(s.anchorNode) || !target.contains(s.focusNode) || !String(s).trim()) return;
      range = s.getRangeAt(0).cloneRange();
    }
    const b = bar();
    b.el.querySelector('[data-undo]').hidden = true;
    b.el.querySelector('[data-state]').textContent = '';
    b.el.onclick = (e) => {
      const act = e.target.closest('[data-act]');
      if (act) return go(MW_ACTS[+act.dataset.act][1]);
      if (e.target.closest('[data-tr]')) { const to = prompt('Translate into which language?', 'English'); if (to) go(`Translate this passage into ${to}.`); return; }
      if (e.target.closest('[data-undo]')) {
        if (area && before !== null) { target.value = before; before = null; target.dispatchEvent(new Event('input', { bubbles: true })); }
        else { target.focus(); document.execCommand('undo'); }
        ctx.changed?.();
        b.el.querySelector('[data-undo]').hidden = true; b.el.querySelector('[data-state]').textContent = 'Put back.';
      }
    };
    const input = b.el.querySelector('input');
    input.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); go(input.value); input.value = ''; } else if (e.key === 'Escape') { b.el.remove(); MWSEL = null; target.focus(); } };
    place(b);
  };
  const later = () => setTimeout(show, 0);
  target.addEventListener('mouseup', later);
  target.addEventListener('keyup', (e) => { if (e.shiftKey || e.key === 'a') later(); });
  if (area) target.addEventListener('select', later);
  target.addEventListener('blur', () => setTimeout(hide, 200));
  target.addEventListener('input', () => { if (MWSEL && MWSEL.target === target && !MWSEL.busy && !MWSEL.el.contains(document.activeElement)) { MWSEL.el.remove(); MWSEL = null; } });
}

/* ------------------------------------------------------------------ on a conversation's page (mail.js calls these) */

/* A reply kept in the mailbox's drafts as the owner writes it, a save a moment after the typing stops and at once when
   they leave the page, as mailKeeper did for the plain form; the browser keeps a copy meanwhile (`mailLocal`). */
function mwKeeper(c, w, { mk = '', did = '', how = () => 'reply', prepared = null, unsaved = false } = {}) {
  const url = `/ws/${S.route.wid}/writer/${encodeURIComponent(c.key)}/keep`;
  let timer = 0, chain = Promise.resolve();
  const now = () => { const f = w.fields(); return { do: how(), to: f.to, cc: f.cc, bcc: f.bcc, html: f.html, sig: f.sig, quote: f.quote, attach: f.attach }; };
  const said = () => JSON.stringify(now());
  let saved = unsaved ? '' : said();   /* as the mailbox has it: nothing to save until it changes */
  const save = () => {
    clearTimeout(timer); timer = 0;
    if (how() === 'forward') return chain;
    chain = chain.then(async () => {
      const v = said();
      if (v === saved || (!did && !mk && !mwHasText(w.fields().html))) return;
      w.note('Saving…');
      try {
        const got = await api(url, 'POST', { ...now(), mk: did ? '' : mk, did });
        did = got.draft || did; saved = v;
        mailLocal(c.key, { ...now(), did, at: Date.now() });
        w.note(w.el.isConnected ? 'Saved in drafts' : '');
      } catch (x) { w.note(`Not saved in the mailbox: ${x.message}`); }
    });
    return chain;
  };
  const typed = () => { mailLocal(c.key, { ...now(), did, at: Date.now() }); clearTimeout(timer); timer = setTimeout(save, MAIL_KEEP_MS); };
  const leave = () => { if (timer) save(); };
  const hide = () => { if (document.hidden) leave(); };
  const gone = () => { leave(); removeEventListener('pagehide', leave); document.removeEventListener('visibilitychange', hide); };
  addEventListener('hashchange', gone, { once: true });
  addEventListener('pagehide', leave);
  document.addEventListener('visibilitychange', hide);
  return {
    typed, flush: save, did: () => did,
    reset() { did = ''; mk = ''; saved = said(); },
    send: async (f) => {
      clearTimeout(timer); timer = 0;
      await chain;
      await api(url, 'POST', { ...now(), mk: did ? '' : mk, did, send: true, prepared: f.prepared || prepared });
      mailLocal(c.key, null); did = ''; saved = '';
      await mail(true);
    },
    discard: () => guard(async () => {
      clearTimeout(timer); timer = 0;
      w.busy(true, 'Discarding…');
      try {
        await chain;
        if (!did && mk) did = (await api(url, 'POST', { ...now(), mk })).draft;
        if (did) await api(`/ws/${S.route.wid}/mail/${encodeURIComponent(c.key)}/redraft/drop`, 'POST', { did });
        mailLocal(c.key, null); did = ''; mk = ''; saved = '';
        await mail(true);
      } catch (x) { w.note(x.message); } finally { if (w.el.isConnected) w.busy(false); }
    }),
  };
}

/* The quoted message under a reply: the conversation's last one sent, as the writer folds it */
function mwQuoteOf(c) {
  const m = [...c.messages].reverse().find((x) => !x.draft) || c.messages[c.messages.length - 1];
  const text = String(m.body || m.snippet || '').slice(0, 20000);
  return { who: m.from.name ? `${m.from.name} <${m.from.address}>` : m.from.address, when: String(m.date || '').slice(0, 16).replace('T', ' '), html: mwHtmlOf(text) };
}
const mwOld = (local) => (local.html !== undefined ? local.html : mwHtmlOf(local.text || ''));   /* a copy kept before the writer */

function mwReplyBar() {
  return `<div class="mailreply"><div class="mailreplybtns">
    <button data-reply="reply" class="pill">${ICON.reply} Reply</button><button data-reply="all" class="pill">${ICON.replyall} Reply all</button><button data-reply="forward" class="pill">${ICON.fwd} Forward</button></div>
    <div class="mwready" hidden></div><div class="mwhost"></div></div>`;
}
function mwReplyWire(c) {
  const box = $('#main .mailreply'), host = box.querySelector('.mwhost'), last = c.messages[c.messages.length - 1];
  const mine = new Set([c.me, ...c.messages.filter((m) => m.me).map((m) => m.from.address)].filter(Boolean));
  const heard = [...c.messages].reverse().find((m) => !m.me) || last;
  const list = (xs) => [...new Set(xs.filter((a) => a && !mine.has(a.address)).map((a) => (a.name ? `${a.name} <${a.address}>` : a.address)))];
  const from = (m) => ((m.reply_to || [])[0] ? [{ name: '', address: m.reply_to[0] }] : [m.from]);
  const drafted = c.messages.some((m) => m.draft);
  const account = (c.messages.find((m) => m.account) || {}).account || '';
  let local = mailLocal(c.key);
  if (local && drafted && local.do !== 'forward') { mailLocal(c.key, null); local = null; }   /* the mailbox has it: its draft */
  let w = null, keep = null, how = 'reply';
  const open = async (kind, f = {}) => {
    if (w && mwHasText(w.fields().html) && !confirm('Start over? What you wrote stays in the drafts.')) return;
    if (keep) await keep.flush();
    how = kind;
    const to = f.to || (kind === 'forward' ? [] : list(kind === 'all' ? [...from(heard), ...heard.to] : from(heard)));
    const cc = f.cc || (kind === 'all' ? list(heard.cc || []) : []);
    w = mailWriter(host, {
      wid: S.route.wid, ck: c.key, mode: kind, to, cc, bcc: f.bcc || [], html: f.html || '', account, prepared: f.prepared || null,
      quote: kind === 'forward' ? null : { ...mwQuoteOf(c), keep: f.quote !== false }, sig: f.sig,
      input: () => keep?.typed(),
      send: (fields) => keep.send(fields),
      extra: [{ label: 'Close', act: () => { keep.flush(); host.innerHTML = ''; w = null; } }, { label: 'Discard', act: () => keep.discard() }],
    });
    keep = mwKeeper(c, w, { did: f.did || '', how: () => how, prepared: f.prepared || null, unsaved: !!f.unsaved });
    if (f.note) w.note(f.note);
    if (f.focus !== false) w.focus();
  };
  box.querySelectorAll('[data-reply]').forEach((b) => { b.onclick = () => open(b.dataset.reply); });
  if (local && (mwHasText(mwOld(local)) || local.did)) {   /* came back before the mailbox showed the draft, or a forward */
    open(local.do || 'reply', { to: local.to ? [].concat(local.to) : undefined, cc: local.cc ? [].concat(local.cc) : undefined, bcc: local.bcc, html: mwOld(local), did: local.did, sig: local.sig, quote: local.quote, focus: false, unsaved: true, note: local.did ? 'Saved in drafts' : 'Not saved yet' })
      .then(() => { if (!local.did && local.do !== 'forward') keep.flush(); });
    return;
  }
  if (drafted) return;
  /* the reply H2H prepared in a thread, ready here to edit and send */
  api(`/ws/${S.route.wid}/writer/${encodeURIComponent(c.key)}/prepared`).then((p) => {
    if (!p || !p.html || w || !host.isConnected) return;
    const ready = box.querySelector('.mwready');
    ready.hidden = false;
    ready.innerHTML = `<span>A reply is ready, prepared by ${esc(typeof agentName === 'function' ? agentName() : 'your agent')}: read it, change it, send it.</span> <a href="#/w/${esc(S.route.wid)}/t/${esc(p.thread)}" class="mu">Its thread</a>`;
    open('all', { to: p.to, cc: [...(p.cc || [])], bcc: p.bcc, html: p.html, prepared: { thread: p.thread, message: p.message, item: p.item }, focus: false });
  }).catch(() => {});
}

/* A draft of the conversation, opened again in the writer: its text as the mailbox keeps it, without the signature and
   the quote, which go again at send. A draft with files is edited in the mailbox, so they stay on it. */
function mwDraftEdit(c) {
  document.querySelectorAll('#main .mailmsg.isdraft').forEach((el) => {
    const view = el.querySelector('.maildraftview'), form = el.querySelector('.maildraftform');
    if (!form) return;
    const m = c.messages.find((x) => x.key === el.dataset.mk);
    if (!m) return;
    const host = document.createElement('div');
    host.className = 'mwhost';
    form.replaceWith(host);
    let w = null, keep = null;
    const addrs = (xs) => (xs || []).map((x) => (x.name ? `${x.name} <${x.address}>` : x.address));
    const open = (focus = true) => {
      view.hidden = true;
      if (!w) {
        w = mailWriter(host, {
          wid: S.route.wid, ck: c.key, mode: 'draft', to: addrs(m.to), cc: addrs(m.cc), bcc: addrs(m.bcc), html: m.draft.html || mwHtmlOf(m.draft.text || ''),
          account: m.account, quote: { ...mwQuoteOf({ messages: c.messages.filter((x) => x.date <= m.date) }) },
          input: () => keep?.typed(), send: (f) => keep.send(f),
          extra: [{ label: 'Close', act: () => { keep.flush(); view.querySelector('.body').innerHTML = mwHasText(w.fields().html) ? esc(w.ed.innerText.trim()) : '<span class="mu">Empty draft</span>'; host.hidden = true; view.hidden = false; } },
            { label: 'Discard', act: () => keep.discard() }],
        });
        keep = mwKeeper(c, w, { mk: m.key, how: () => 'draft' });
      }
      host.hidden = false;
      if (focus) w.focus();
    };
    view.onclick = () => open();
    view.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } };
    if (el.classList.contains('last')) open(false);
  });
}

/* A LinkedIn or WhatsApp reply stays plain text, with the AI of the writer: the bar on a selection, and Draft a reply */
function mwChatAi(c) {
  const form = $('#main .maildraft form');
  if (!form) return;
  mwSelAi(form.text, { wid: S.route.wid, ck: c.key, whole: () => form.text.value });
  const b = document.createElement('button');
  b.type = 'button'; b.className = 'mwai'; b.textContent = '✦ Draft a reply'; b.title = 'Write a reply for you to edit (one Haiku step)';
  form.querySelector('.inline').insertBefore(b, form.querySelector('.mailerr'));
  b.onclick = () => guard(async () => {
    const say = prompt('What should it say? (optional)', '');
    if (say === null) return;
    if (form.text.value.trim() && !confirm('Replace what you wrote with a drafted reply?')) return;
    b.disabled = true; form.querySelector('.mailerr').textContent = 'Drafting a reply…';
    try {
      const got = await api(`/ws/${S.route.wid}/writer/draft`, 'POST', { ck: c.key, say });
      form.text.value = got.text || '';
      form.text.dispatchEvent(new Event('input', { bubbles: true }));
      form.querySelector('.mailerr').textContent = 'Drafted for you: read it, change it, then send.';
    } finally { b.disabled = false; }
  });
}

/* ------------------------------------------------------------------ Preferences → Mail & calls: the signatures */

async function mailSignatures(wid) {
  const sec = $('#wsigs');
  if (!sec) return;
  const [boxes, sigs] = await Promise.all([mwBoxes(wid), api('/writer/signatures')]);
  if (!boxes.length) return;
  sec.hidden = false;
  sec.innerHTML = `<h3>Signatures</h3><p class="mu">Shown under what you write in Swim, and added when it goes. Gmail's own is used unless you write one here; Outlook's cannot be read, so write it here.</p>
    ${boxes.map((b) => `<label class="stack mwsigpref"><span>${esc(b.from || b.name || b.id)} <span class="mu">${esc(b.app)}</span></span>
      <textarea rows="3" data-sigacc="${esc(b.id)}" placeholder="${b.app === 'gmail' ? 'Gmail’s own signature' : 'Your signature for this mailbox'}">${esc(sigs[b.id] || '')}</textarea></label>`).join('')}
    <span class="mu" data-sigsaid></span>`;
  sec.querySelectorAll('[data-sigacc]').forEach((t) => {
    t.onchange = () => guard(async () => {
      await api('/writer/signatures', 'PUT', { account: t.dataset.sigacc, text: t.value });
      delete MW.boxes[wid];
      sec.querySelector('[data-sigsaid]').textContent = 'Saved.';
    });
  });
}

/* An email card an agent wrote (compose.js) gets the same bar on a selection of its text, the first time it is focused */
document.addEventListener('focusin', (e) => {
  const ed = e.target.closest?.('.block.email .emed');
  if (!ed || ed.dataset.mwai) return;
  ed.dataset.mwai = '1';
  mwSelAi(ed, { wid: S.route.wid, ck: '', whole: () => ed.innerText, changed: () => ed.dispatchEvent(new Event('input', { bubbles: true })) });
});
