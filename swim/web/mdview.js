'use strict';
/* The Markdown viewer and editor of the projector: every .md text worked on is shown here, a file the conversation
   names (files.js: read, edited, saved) or a projection (read only). The text is edited as it reads, never as code:
   the drawn text is the editor (contenteditable), and what it holds is written back as Markdown.

   The source is cut into blocks (`mdBlocks`: a heading, a paragraph, a list, a quote, a code fence), each drawn by md()
   as one element that remembers its source (`_src`). Saving writes each block the owner did not touch as it was, and
   only the ones touched from what is on screen (`mdOfBlock`): a text is never reformatted by being opened. What cannot
   be typed in as text (a table, a code block, a drawing) is one piece, edited as Markdown from the menu or a double click.

   Cursor first: a right click offers the menu (ask for an edit, annotate, the block's level, lists, quote, bold…);
   Shift + right click gives the system's own. With a selection, two icons show: Edit and Annotate (Ctrl+E, Ctrl+A on a
   Mac; Alt+E, Alt+A elsewhere, where Ctrl+A selects all). With no selection the same keys are about the cursor's place:
   at the end of a block or on an empty line, the place between two blocks.
   - Annotate: the note, with the passage, goes with the next message as an attachment (annotate.js).
   - Edit: the note is sent now, and the agent changes that passage only, keeping its style. The file is read again
     when it changes on disk, and Undo puts back what it was before.
   A note is a comment in the margin, level with its passage, as in a word processor shared with a teammate: it stays
   until it is done. Waiting for the next message first (its × takes it out), then sent (kept in the browser's storage,
   `mdnotes`, so it is there when the text is opened again). It is done when its passage changed on disk (`mdNoteDone`),
   or when the owner resolves it; an agent that leaves the passage as it is answers on a line `Note <id>: …` of its
   reply (`mdNoteReply`), shown under the note.
   Once an edit is asked, or a message leaves with notes, the letters of the passage shuffle (`mdShuffle`), over the
   text and never in it, for as long as the agent has it (its turn runs, the note not answered): meanwhile the passage
   cannot be typed in, so the owner and the agent never change the same place at once.
   The helpers that need no page are at the top (tests/desktop/mdview.test.js). */
const MD_LI = /^\s*([-*]|\d+\.)\s+/;
function mdBlocks(text) {
  const out = [];
  let cur = null, fence = false;
  String(text).split('\n').forEach((l, i) => {
    const fenced = l.trim().startsWith('```');
    if (!fence && !l.trim()) { cur = null; return; }
    let kind = 'p';
    if (fence || fenced) kind = 'code';
    else if (/^#{1,6}\s/.test(l)) kind = 'h';
    else if (/^\s{0,3}>/.test(l)) kind = 'q';
    else if (MD_LI.test(l)) kind = /^\s*\d/.test(l) ? 'ol' : 'ul';
    else if (cur && (cur.kind === 'ul' || cur.kind === 'ol') && /^\s+\S/.test(l)) kind = cur.kind;   /* an item going on */
    if (!cur || kind === 'h' || cur.kind !== kind) { cur = { a: i + 1, b: i + 1, kind, lines: [] }; out.push(cur); }
    cur.lines.push(l); cur.b = i + 1;
    if (fenced) { fence = !fence; if (!fence) cur = null; }
  });
  return out.map((b) => ({ a: b.a, b: b.b, kind: b.kind, text: b.lines.join('\n') }));
}
/* What is on screen, back to Markdown: the inside of a block, then a block. */
function mdInline(node) {
  let out = '';
  for (const c of node.childNodes) {
    if (c.nodeType === 3) { out += c.nodeValue.replace(/ /g, ' '); continue; }
    if (c.nodeType !== 1) continue;
    const t = c.tagName;
    if (t === 'BR') { out += '\n'; continue; }
    if (t === 'CODE') { out += '`' + c.textContent + '`'; continue; }
    const inner = mdInline(c), m = /^(\s*)([\s\S]*?)(\s*)$/.exec(inner);
    const wrap = (w) => (m[2] ? m[1] + w + m[2] + w + m[3] : inner);
    if (t === 'B' || t === 'STRONG') out += wrap('**');
    else if (t === 'I' || t === 'EM') out += wrap('*');
    else if (t === 'A') { const to = (c.dataset && (c.dataset.cite || c.dataset.path)) || c.getAttribute('href') || ''; out += to && to !== '#' && m[2] ? `[${inner}](${to})` : inner; }
    else if (/^(P|DIV|LI|H[1-6]|BLOCKQUOTE|UL|OL)$/.test(t)) out += (out && !out.endsWith('\n') ? '\n' : '') + inner + '\n';
    else out += inner;
  }
  return out;
}
function mdOfBlock(el) {
  if (el._raw) return el._src || '';
  const t = el.tagName, text = (n) => mdInline(n).replace(/^\n+|\s+$/g, '');
  if (/^H[1-6]$/.test(t)) return '#'.repeat(+t[1]) + ' ' + text(el).replace(/\s*\n\s*/g, ' ');
  if (t === 'UL' || t === 'OL') return [...el.childNodes].filter((c) => c.tagName === 'LI').map((li, i) => (t === 'OL' ? `${i + 1}. ` : '- ') + text(li).replace(/\s*\n\s*/g, ' ')).join('\n');
  if (t === 'BLOCKQUOTE') return text(el).split('\n').map((l) => ('> ' + l).trimEnd()).join('\n');
  return text(el);
}
/* Letters shuffled, for the passage an edit or a note was sent about: each letter becomes another of its kind (a capital,
   a small letter, a digit), spaces and marks stay, and the first `keep` are back as written. */
function mdShuffle(s, keep = 0, rnd = Math.random) {
  const pick = (set) => set[Math.floor(rnd() * set.length)];
  return [...s].map((ch, i) => (i < keep ? ch : /\p{Lu}/u.test(ch) ? pick('ABCDEFGHKLMNOPRSTUVXYZ') : /\p{L}/u.test(ch) ? pick('abcdeghknopqrsuvxyz') : /\d/.test(ch) ? pick('0123456789') : ch)).join('');
}
/* A note's life after it is sent. Sent: a message of the owner carries its attachment, named after it. Answered: a
   reply holds a line `Note <id>: …`, the last one wins. Done: its passage is no longer in the text as it was (for a
   place between two blocks: the two are no longer next to each other). */
const mdNoteId = (rnd = Math.random) => 'n-' + Math.floor(rnd() * 36 ** 6).toString(36).padStart(6, '0');
const mdNoteSent = (messages, id) => (messages || []).some((m) => m.role === 'user' && (m.files || []).some((f) => String(f.name || '').includes(id)));
function mdNoteReply(messages, id) {
  const re = new RegExp('^[\\s>*_-]*Note\\s+`?' + id + '`?[*_]*\\s*:[*_]*\\s*(.+)$', 'mi');
  let out = '';
  for (const m of messages || []) { const hit = m.role !== 'user' && re.exec(m.text || ''); if (hit) out = hit[1].trim(); }
  return out;
}
function mdNoteDone(n, text) {
  const was = n.kind === 'between' ? n.ctx : n.passage;
  if (!was) return false;
  if (n.kind === 'between' && n.end) return !text.trimEnd().endsWith(was.trimEnd());
  return n.kind === 'between' && n.start ? !text.startsWith(was) : !text.includes(was);
}
const mdNoteAsk = (id) => `If you leave it as it is (an answer, a question, a disagreement), say so in your reply on a line of its own that starts with \`Note ${id}:\`. I read that line beside the passage, as a comment on it.`;
const mdPlace = (n) => (n.kind === 'between' ? `between line ${n.after} and line ${n.before}` : n.kind === 'at' ? `at line ${n.a}` : n.a === n.b ? `line ${n.a}` : `lines ${n.a} to ${n.b}`);
/* The note an Annotate attaches (read by the agent, as annotateMd's). */
function docNoteMd(f, note) {
  const n = f.anchor;
  return [`# Note on ${f.title}`, '', note || '(no comment)', '',
    f.path ? `- File: \`${f.path}\`` : `- Document: ${f.title} (a projection, not a file of the folder)`,
    `- Where: ${mdPlace(n)}${n.kind === 'between' ? ' (the note is about the place, not a passage)' : ''}`,
    n.quote ? `- Selected text: “${n.quote}”` : '',
    f.nid ? `- Note id: ${f.nid}. ${mdNoteAsk(f.nid).replace('If you leave it', 'If you leave the text')}` : '',
    n.passage ? `\n## The passage\n\n\`\`\`md\n${n.passage}\n\`\`\`` : ''].filter((x) => x !== '').join('\n') + '\n';
}
/* What an Edit sends: the agent changes this place and nothing else, and keeps how the text looks. */
function docEditText(path, n, note, id) {
  const where = n.kind === 'between' ? `Insert something ${mdPlace(n)} of \`${path}\`.` : `Edit \`${path}\`, ${mdPlace(n)}.`;
  return [`${where} Change nothing else in the file, and do it directly: do not ask first. Keep the style of the text as it is (heading level, emphasis, list markers, quote and code formatting, tone, language), unless my feedback says otherwise.`,
    n.quote && n.kind === 'text' ? `\nWhat I selected: “${n.quote}”` : '',
    n.passage ? `\nThe passage:\n${n.passage.split('\n').map((l) => '> ' + l).join('\n')}` : '', `\nMy feedback: ${note}`, id ? `\n${mdNoteAsk(id)}` : ''].filter((x) => x !== '').join('\n');
}

const MDPIC = {
  edit: '<svg aria-hidden="true" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/></svg>',
  note: '<svg aria-hidden="true" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 5.5h15v10.5h-8l-4 3.5v-3.5h-3z"/></svg>',
};
/* One block of the source as one element that remembers it. What md() draws as several, or as something that is not
   text to type in, is one piece (`_raw`), written back as it was. */
function mdEl(text) {
  const t = document.createElement('div'), lines = text.split('\n'), quote = lines.every((l) => /^\s{0,3}>/.test(l)), h = /^(#{1,6})\s/.exec(text);
  t.innerHTML = md(quote ? lines.map((l) => l.replace(/^\s{0,3}>\s?/, '')).join('\n') : text);
  const one = t.childNodes.length === 1 && t.children.length === 1 ? t.firstElementChild : null;
  let el = null;
  if (one && quote) { if (one.tagName === 'P') { el = document.createElement('blockquote'); el.innerHTML = one.innerHTML; } }
  else if (one && h && one.tagName === 'H3') { el = document.createElement('h' + h[1].length); el.innerHTML = one.innerHTML; }
  else if (one && /^(P|UL|OL)$/.test(one.tagName)) el = one;
  if (!el) {
    el = document.createElement('div'); el.className = 'mdraw'; el.contentEditable = 'false'; el._raw = true;
    el.innerHTML = (quote ? md(text) : t.innerHTML) || `<pre class="kpre">${esc(text)}</pre>`;
  }
  el._src = text; el._md0 = mdOfBlock(el);
  return el;
}

function mdView(box, p, src) {
  const wid = (B.cur && B.cur.wid) || S.route.wid, V = { base: '', stamp: null, writable: false, before: null, wait: 0, notes: [], tail: '', range: null, soon: 0, path: '', sig: '', polled: 0, until: 0, late: false, clash: null };
  const HOT = MAC ? 'Ctrl' : 'Alt', canEdit = () => V.writable && !!V.path && S.route.page === 'thread' && !!S.route.arg;
  box.innerHTML = `<div class="mdv"><div class="mdhead">
      <div class="mdbar" hidden>
        <select class="mdlevel" title="The level of the block the cursor is in" aria-label="Text level">
          <option value="" disabled selected>Level</option><option value="0">Text</option>${[1, 2, 3, 4, 5, 6].map((n) => `<option value="${n}">Heading ${n}</option>`).join('')}</select>
        <button type="button" data-s="b" title="Bold"><b>B</b></button><button type="button" data-s="i" title="Italic"><i>I</i></button>
        <button type="button" data-s="code" title="Code">&lt;/&gt;</button>
        <button type="button" data-s="ul" title="Bulleted list">•&thinsp;—</button><button type="button" data-s="ol" title="Numbered list">1.&thinsp;—</button>
        <button type="button" data-s="quote" title="Quote">“ ”</button><button type="button" data-s="link" title="Link">Link</button></div>
      <span class="fname mu"></span><span class="fstate mu"></span>
      <button type="button" data-a="undo" title="Put back the text from before the last Edit" hidden>Undo edit</button>
      <button type="button" class="pill" data-a="save" title="Save (⌘S)" hidden>Save</button></div>
    <div class="mdread pscroll"><div class="mdpage"><div class="msg"><div class="body doc mdbody" tabindex="0" spellcheck="true"></div></div><div class="mdnotes"></div></div></div>
    <div class="fnote mu" hidden></div></div>`;
  const $m = (s) => box.querySelector(s), mdv = $m('.mdv'), body = $m('.mdbody'), rd = $m('.mdread');
  const note = (s) => { $m('.fnote').textContent = s || ''; $m('.fnote').hidden = !s; };

  /* ---------------------------------------- the text, from what is on screen */
  function render(text) {
    V.tail = /\n*$/.exec(text)[0];
    body.textContent = '';
    let prev = 0, last = null;
    for (const b of mdBlocks(text)) { const el = mdEl(b.text); el._pre = b.a - prev - 1; el._after = last; prev = b.b; last = el; body.appendChild(el); }
    if (!body.firstChild) body.innerHTML = '<p><br></p>';
    body.contentEditable = V.writable ? 'true' : 'false';
  }
  /* Each block's Markdown and its lines (`_a`, `_b`; 0 for an empty line). A block not touched is written as it was,
     with the blank lines it had above it. */
  function layout() {
    let text = '', b = 0, last = null;
    for (const el of body.children) {
      const now = mdOfBlock(el), fresh = el._src === undefined || now !== el._md0, mdText = fresh ? now : el._src;
      if (!mdText.trim()) { el._a = el._b = 0; continue; }
      const kept = !fresh && el._pre !== undefined && el._after === last && !(last && last._fresh);
      const pre = !last ? (fresh ? 0 : el._pre || 0) : kept ? el._pre : Math.max(1, el._pre || 0);
      text += '\n'.repeat(last ? pre + 1 : pre) + mdText;
      el._a = b + pre + 1; el._b = b = el._a + mdText.split('\n').length - 1; el._fresh = fresh; el._md = mdText; el._pre1 = pre; el._last = last; last = el;
    }
    return text + (text ? V.tail || '\n' : V.tail);
  }
  const text = () => layout();
  function state() {
    const dirty = V.writable && text() !== V.base;
    $m('.fstate').textContent = !V.writable ? 'Read only' : dirty ? 'Edited' : V.wait ? 'The agent is editing…' : '';
    $m('[data-a="save"]').hidden = !dirty;
    $m('[data-a="undo"]').hidden = V.before === null;
    $m('.mdbar').hidden = !V.writable;
    return dirty;
  }
  const changed = () => { clearTimeout(V.soon); V.soon = setTimeout(() => {
    if (!box.isConnected) return;
    const dirty = state(); drawNotes();
    if (V.path && V.writable) { if (dirty) FILES.drafts[V.path] = { text: text(), stamp: V.stamp, md: true }; else delete FILES.drafts[V.path]; }
  }, 200); };
  const take = (t) => { render(t); V.base = text(); drawNotes(); };   /* a text read from the disk */
  async function load() {
    try {
      /* a projection is a copy: the file it was made from is the one edited, while it is there; else the copy itself */
      const kin = !p.file && !p.source && S.thread ? [...(S.thread.projections || [])].reverse().find((q) => q.title === p.title && q.name === p.name && q.source) : null;   /* projected before sources were kept: the file its later projections name */
      const tries = p.file ? [p.file] : [p.source, kin && kin.source, B.cur && B.cur.p === p && p.name && !p.url ? `.swim/projections/${B.cur.tid}/${p.id}/${p.name}` : ''].filter(Boolean);
      let f = null;
      for (const c of tries) {
        try { f = await fapi(wid, 'read', c); } catch (err) { if (p.file) throw err; f = null; }
        if (f && f.text === null && p.file) { note(`${f.name} cannot be shown here. ${f.why}`); return; }
        if (f && f.text !== null) break;
        f = null;
      }
      if (f) {
        V.path = f.path; V.stamp = f.stamp; V.writable = !!f.writable;
        $m('.fname').textContent = p.file ? f.name : p.title || f.name; $m('.fname').title = f.path;
        V.notes = mdKept().map((x) => ({ ...x, state: 'sent' }));
        take(f.text);
        const draft = FILES.drafts[f.path];
        if (draft && draft.md && V.writable) { render(draft.text); drawNotes(); if (draft.stamp !== f.stamp) note('This file changed on disk while you were editing it. Your text is shown; saving it will be refused.'); }
      } else {
        V.writable = false; take(await projText(src));
        $m('.fname').textContent = p.title || p.name || '';
      }
      state();
      if (p.line && V.path) { layout(); const el = [...body.children].find((x) => x._b >= p.line); if (el) el.scrollIntoView({ block: 'center' }); }
    } catch (err) { note(err.message); }
  }
  async function save() {
    if (!V.writable || text() === V.base) return true;
    try {
      const t = text(), r = await api(`/ws/${wid}/files/read`, 'PUT', { path: V.path, text: t, stamp: V.stamp });
      V.base = t; V.stamp = r.stamp; delete FILES.drafts[V.path]; note('');
      for (const el of body.children) if (el._a && el.tagName !== 'TEXTAREA') Object.assign(el, { _src: el._md, _md0: mdOfBlock(el), _pre: el._pre1, _after: el._last });   /* what is saved is each block's source now */
    } catch (err) { note(err.message); state(); return false; }
    state(); return true;
  }
  /* the file read again when it changed on disk (never over what the owner is typing) */
  async function refresh() {
    V.polled = Date.now();
    try {
      const f = await fapi(wid, 'read', V.path);
      if (f.stamp === V.stamp || f.text === null) return;
      if (mdv.querySelector('.mdcard, .mdrawsrc')) { V.late = true; return; }   /* a note being written: once it is closed */
      const mine = text() === V.base ? false : merged(f.text);
      if (mine === null) {   /* the same place changed on both sides: the owner's text stays, and they are told once */
        if (V.clash !== f.stamp) { V.clash = f.stamp; note('This file changed on disk in a place you are editing. Your text is shown; saving it will be refused.'); }
        return;
      }
      V.late = false; V.stamp = f.stamp; drop('.mdpop, .mdmenu');
      if (!mine && patch(f.text)) return;   /* only the blocks that changed were drawn again */
      const at = spot();
      take(f.text);
      if (mine) { mine(); drawNotes(); changed(); }
      respot(at);
    } catch (err) { /* tried again */ }
  }
  /* A text changed on disk while nothing here is unsaved: only the blocks that differ are drawn again, the rest of the
     page (the cursor, the place on screen, the selection) is not touched; the new ones are tinted a moment. False when
     the result would not read as the file does: the caller draws it all. */
  function patch(text) {
    const nb = mdBlocks(text), old = [...body.children];
    if (!old.length || old.some((e) => e._src === undefined || e.tagName === 'TEXTAREA')) return false;
    let a = 0, z = 0;
    while (a < old.length && a < nb.length && old[a]._src === nb[a].text) a++;
    while (z < old.length - a && z < nb.length - a && old[old.length - 1 - z]._src === nb[nb.length - 1 - z].text) z++;
    const y = rd.getBoundingClientRect().top, keep = old.slice(old.length - z).find((e) => e.getBoundingClientRect().bottom > y), y0 = keep ? keep.getBoundingClientRect().top : 0;
    const fresh = nb.slice(a, nb.length - z).map((b) => mdEl(b.text));
    for (const e of old.slice(a, old.length - z)) e.remove();
    if (a) old[a - 1].after(...fresh); else body.prepend(...fresh);
    let prev = 0, last = null;
    [...body.children].forEach((el, i) => { el._pre = nb[i].a - prev - 1; el._after = last; prev = nb[i].b; last = el; });
    V.tail = /\n*$/.exec(text)[0];
    const now = layout();
    if (now !== text) return false;
    V.base = now;
    if (keep && rd.getBoundingClientRect().top + 1 < keep.getBoundingClientRect().bottom) rd.scrollTop += keep.getBoundingClientRect().top - y0;   /* what was read stays where it was */
    for (const el of fresh) { el.classList.add('mdnew'); setTimeout(() => el.classList.remove('mdnew'), 2600); }
    drawNotes(); state();
    return true;
  }
  /* The owner's unsaved changes put on the text as it now is on disk: each block they changed must still be there as
     it was, once; each block they added goes after the one it followed. Null when that cannot be told for sure (the
     same block changed on disk, a block removed or moved here): nothing is guessed. Else, what puts them back. */
  function merged(theirs) {
    layout();
    const kids = [...body.children].filter((e) => e._a), olds = kids.filter((e) => e._src !== undefined), base = mdBlocks(V.base).map((b) => b.text);
    if (olds.length !== base.length || olds.some((e, i) => e._src !== base[i])) return null;
    const tb = mdBlocks(theirs).map((b) => b.text), one = (src) => tb.filter((x) => x === src).length === 1, ops = [];
    let prev = null, run = null;
    for (const el of kids) {
      if (el._src === undefined) { if (!run) { if (prev && !one(prev._src)) return null; ops.push(run = { after: prev ? prev._src : null, els: [] }); } run.els.push(el); continue; }
      prev = el; run = null;
      if (el._fresh) { if (!one(el._src)) return null; ops.push({ src: el._src, html: el.innerHTML }); }
    }
    /* done on the text drawn again from the disk: a block changed here keeps its source there, so it still reads as changed */
    return () => {
      const by = (src) => [...body.children].find((e) => e._src === src);
      for (const op of ops) {
        if (op.els) { if (op.after === null) body.prepend(...op.els); else by(op.after).after(...op.els); }
        else by(op.src).innerHTML = op.html;
      }
    };
  }
  /* Where the owner is (the block at the top of the screen, the cursor), kept over a text drawn again. */
  function spot() {
    layout();
    const r = document.activeElement === body ? selRange() : null, cel = r && top(r.startContainer, r.startOffset), y = rd.getBoundingClientRect().top;
    let off = 0; if (cel) { try { const t = document.createRange(); t.selectNodeContents(cel); t.setEnd(r.startContainer, r.startOffset); off = t.toString().length; } catch (err) { off = 0; } }
    const vis = [...body.children].find((e) => e._a && e.getBoundingClientRect().bottom > y);
    return { cmd: cel ? cel._md : null, off, vmd: vis ? vis._md : null, vy: vis ? vis.getBoundingClientRect().top : 0, st: rd.scrollTop };
  }
  function respot(k) {
    const kids = [...body.children], by = (m) => (m ? kids.find((e) => e._src === m) || kids.find((e) => mdOfBlock(e) === m) : null), v = by(k.vmd), c = by(k.cmd);
    if (v) rd.scrollTop += v.getBoundingClientRect().top - k.vy; else rd.scrollTop = k.st;
    if (!c || c._raw) return;
    const walk = document.createTreeWalker(c, NodeFilter.SHOW_TEXT); let left = k.off, node = null;
    while (walk.nextNode()) { node = walk.currentNode; if (left <= node.nodeValue.length) break; left -= node.nodeValue.length; }
    const r = document.createRange(); if (node) r.setStart(node, Math.min(left, node.nodeValue.length)); else r.setStart(c, 0);
    r.collapse(true); body.focus({ preventScroll: true }); const s = getSelection(); s.removeAllRanges(); s.addRange(r);
  }
  /* after an Edit: look at the file until the agent is done, take in what it wrote */
  function watch() {
    clearInterval(V.wait); const t0 = Date.now();
    V.wait = setInterval(async () => {
      if (!box.isConnected) return clearInterval(V.wait);
      await refresh();
      if ((Date.now() - t0 > 4000 && !(S.thread && S.thread.running)) || Date.now() - t0 > 600000) { clearInterval(V.wait); V.wait = 0; }
      state();
    }, 2000);
  }

  /* ---------------------------------------------- a place in the text */
  const top = (n, offset) => {
    if (n === body) return body.children[Math.min(offset || 0, body.children.length - 1)] || null;
    let e = n && (n.nodeType === 1 ? n : n.parentNode);
    while (e && e.parentNode !== body) e = e.parentNode;
    return e || null;
  };
  const inBody = (n) => !!n && body.contains(n);
  const selRange = () => { const s = getSelection(); return s.rangeCount && inBody(s.anchorNode) && inBody(s.focusNode) ? s.getRangeAt(0) : null; };
  function anchor(r, rect) {
    const lines = layout().split('\n'), A = top(r.startContainer, r.startOffset), Z = top(r.endContainer, r.endOffset);
    if (!A || !Z) return null;
    const near = (el, dir) => { let e = el; while (e && !e._a) e = dir < 0 ? e.previousElementSibling : e.nextElementSibling; return e; };
    const pass = (a, b) => lines.slice(a - 1, b).join('\n').slice(0, 3000);
    const where = rect || (r.getClientRects().length ? r.getBoundingClientRect() : A.getBoundingClientRect());
    if (!r.collapsed) {
      const a = near(A, 1), z = near(Z, -1);
      const off = (el, node, o) => { try { const t = document.createRange(); t.selectNodeContents(el); t.setEnd(node, o); return t.toString().length; } catch (err) { return 0; } };
      const spans = blocksOf(r).map((el) => ({ el, s: el === A ? off(A, r.startContainer, r.startOffset) : 0, e: el === Z && !Z._raw ? off(Z, r.endContainer, r.endOffset) : Infinity }));
      if (a && z && a._a <= z._b) return { spans, kind: 'text', a: a._a, b: z._b, quote: r.toString().replace(/\s+/g, ' ').trim().slice(0, 400), passage: pass(a._a, z._b), rect: where, el: a };
    }
    if (A._a && A._raw) return { kind: 'text', a: A._a, b: A._b, quote: '', passage: pass(A._a, A._b), rect: where, el: A };
    let atEnd = false;
    try { const t = document.createRange(); t.selectNodeContents(A); t.setStart(r.startContainer, r.startOffset); atEnd = !t.toString().trim(); } catch (err) { /* the caret is on the block itself */ }
    if (A._a && !atEnd) return { kind: 'at', a: A._a, b: A._b, quote: '', passage: pass(A._a, A._b), rect: where, el: A };
    /* at the end of a block, or on an empty line: the place between two blocks */
    const prev = A._a ? A : near(A.previousElementSibling, -1), next = near(A.nextElementSibling, 1), after = prev ? prev._b : 0;
    const before = next ? next._a : after + 1;   /* `ctx`: the two blocks as they stand, to tell later that something came between them */
    return { kind: 'between', after, before, a: 0, b: 0, quote: '', passage: '', ctx: lines.slice(Math.max(after - 1, 0), next ? before : lines.length).join('\n'), start: !after, end: !next, rect: where, el: prev || next || A };
  }

  /* ---------------------------------------------- the letters shuffle
     A copy of each block is laid over it and the block hidden: the text itself is never touched, so nothing of the
     animation can be saved. Returns what stops it (the letters come back from the left, then the copy goes). */
  function shuffle(n) {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return () => {};
    const page = $m('.mdpage'), fx = [];
    const lay = (el, html) => { const o = document.createElement('div'); o.className = 'msg mdfx'; o.innerHTML = `<div class="body doc mdbody">${html}</div>`; page.appendChild(o); fx.push({ o, el }); return o; };
    if (n.kind === 'between') {   /* a place: a line of letters where the new text will come */
      if (n.el && n.el.isConnected) { const o = lay(n.el, '<p><span class="mdshuf"></span></p>'); o.classList.add('gap'); o._under = n.after > 0; o.querySelector('.mdshuf')._o = 'Lorem ipsum dolor sit amet consectetur'; o.querySelector('.mdshuf')._gap = true; }
    } else for (const sp of n.spans || (n.el ? [{ el: n.el, s: 0, e: Infinity }] : [])) {
      if (!sp.el || !sp.el.isConnected) continue;
      const o = lay(sp.el, ''), copy = sp.el.cloneNode(true); copy.removeAttribute('contenteditable'); copy.classList.remove('noted', 'mdon');
      o.firstChild.appendChild(copy);
      const walk = document.createTreeWalker(copy, NodeFilter.SHOW_TEXT), nodes = []; while (walk.nextNode()) nodes.push(walk.currentNode);
      let at = 0;
      for (const t of nodes) {
        const len = t.nodeValue.length, s = Math.max(sp.s - at, 0), e = Math.min(sp.e - at, len); at += len;
        if (e <= s) continue;
        const mid = t.splitText(s); mid.splitText(e - s);
        const span = document.createElement('span'); span.className = 'mdshuf'; span._o = mid.nodeValue; mid.replaceWith(span); span.textContent = span._o;
      }
      sp.el.classList.add('mdbusy'); if (!sp.el._raw) sp.el.contentEditable = 'false';   /* the agent has this passage: not typed in meanwhile */
    }
    let keep = -1;
    const tick = () => {
      const y0 = page.getBoundingClientRect();
      for (const f of fx) {
        if (!f.el.isConnected) { f.o.remove(); continue; }
        const r = f.el.getBoundingClientRect();
        Object.assign(f.o.style, { left: r.left - y0.left + 'px', width: r.width + 'px', top: (f.o.classList.contains('gap') ? (f.o._under ? r.bottom : r.top - 22) : r.top) - y0.top + 'px' });
        f.o.querySelectorAll('.mdshuf').forEach((s) => { s.textContent = s._gap && keep >= 0 ? mdShuffle(s._o).slice(0, Math.max(0, s._o.length - keep)) : mdShuffle(s._o, Math.max(keep, 0)); });
      }
      if (keep >= 0) keep += 3;
    };
    const end = () => { clearInterval(timer); for (const f of fx) { f.o.remove(); if (f.o.classList.contains('gap')) continue; f.el.classList.remove('mdbusy'); if (!f.el._raw) f.el.removeAttribute('contenteditable'); } };
    tick(); const timer = setInterval(() => { if (!box.isConnected) return end(); tick(); if (keep > 400) end(); }, 55);
    return () => { if (keep < 0) { keep = 0; const most = Math.max(0, ...fx.flatMap((f) => [...f.o.querySelectorAll('.mdshuf')].map((s) => s._o.length))); setTimeout(end, Math.min(900, most / 3 * 55 + 80)); } };
  }

  /* ---------------------------------------------- the note's card */
  const drop = (sel) => mdv.querySelectorAll(sel).forEach((x) => x.remove());
  const closeCard = () => { drop('.mdcard'); body.querySelectorAll('.mdon').forEach((x) => x.classList.remove('mdon')); };
  const float = (el, rect, w, h, above) => {
    mdv.appendChild(el);
    const bx = mdv.getBoundingClientRect(), y = above && rect.top - bx.top - h - 6 > 4 ? rect.top - bx.top - h - 6 : rect.bottom - bx.top + 6;
    el.style.left = Math.max(8, Math.min(rect.left - bx.left, bx.width - w - 8)) + 'px';
    el.style.top = Math.max(8, Math.min(y, bx.height - h - 8)) + 'px';
  };
  function openCard(n, kind) {
    closeCard(); drop('.mdpop, .mdmenu');
    const c = document.createElement('div'), edit = kind === 'edit' && canEdit(); c.className = 'mdcard';
    c.innerHTML = `<div class="mdwhere mu">${edit ? MDPIC.edit : MDPIC.note}<span>${esc(n.quote ? `“${n.quote.slice(0, 70)}${n.quote.length > 70 ? '…' : ''}”` : mdPlace(n))}</span></div>
      <textarea rows="3" placeholder="${edit ? (n.kind === 'between' ? 'What should go here?' : 'What should change?') : 'Your note on this…'}"></textarea>
      <div class="mdacts mu"><span>${edit ? 'The agent edits this only, now' : 'Attached to your next message'}</span><button type="button" data-c="close" aria-label="Close" title="Close (Escape)">&times;</button><button type="button" class="pill" data-c="go" title="${edit ? 'Send it to the agent' : 'Add it to the message box'} (Enter)">${edit ? 'Send' : 'Add'}</button></div>`;
    float(c, n.rect, 330, 150);
    if (n.el) n.el.classList.add('mdon');
    const t = c.querySelector('textarea'); t.focus();
    const go = () => guard(async () => {
      const said = t.value.trim();
      if (!said) return;
      if (V.writable && !(await save())) return;   /* the lines told are the file's */
      const at = n, id = mdNoteId(), kept = { ...at, rect: undefined, el: undefined, spans: undefined };
      if (!edit) {
        const f = { doc: true, nid: id, title: p.title || p.name || (V.path || '').split('/').pop() || 'document', path: V.path || '', selector: `${V.path || p.title || 'document'}:${at.a || at.after}`, anchor: kept };
        annotateAttach(f, said);
        V.notes.push({ id, kind: 'note', state: 'draft', f, said, anchor: kept, tries: 0 });
        closeCard(); drawNotes(); return;
      }
      V.before = V.base;
      await api(`/ws/${wid}/threads/${S.route.arg}/messages`, 'POST', { text: docEditText(V.path, at, said, id), files: [], now: false });
      V.notes.push({ id, kind: 'edit', state: 'sent', live: true, said, anchor: kept, tid: S.route.arg, t: Date.now() }); mdKeep();
      closeCard(); drawNotes(); watch(); state(); if (typeof thread === 'function') thread(false);
    });
    c.onclick = (e) => { if (e.target.closest('[data-c="close"]')) closeCard(); else if (e.target.closest('[data-c="go"]')) { if (t.value.trim()) go(); else t.focus(); } };
    t.onkeydown = (e) => {
      if (e.key === 'Escape') { e.stopPropagation(); closeCard(); body.focus(); }
      else if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); go(); }
    };
  }
  function act(kind, range, rect) {
    if (kind === 'edit' && !canEdit()) return note(V.path ? 'An edit is asked from a thread, on a file that can be written. Annotate it instead.' : 'This text is read only. Annotate it instead.');
    const r = range || selRange() || V.range, n = r && anchor(r, rect);
    if (!n) return note('Click in the text first.');
    note(''); openCard(n, kind);
  }

  /* -------------------------------- with a selection: the two icons */
  function pop() {
    drop('.mdpop');
    const r = selRange();
    if (!r || r.collapsed || !r.toString().trim() || mdv.querySelector('.mdcard, .mdmenu')) return;
    const el = document.createElement('div'); el.className = 'mdpop';
    el.innerHTML = (canEdit() ? `<button type="button" data-k="edit" title="Ask for an edit of this (${HOT}+E)" aria-label="Ask for an edit">${MDPIC.edit}</button>` : '')
      + `<button type="button" data-k="annotate" title="Annotate this (${HOT}+A)" aria-label="Annotate">${MDPIC.note}</button>`;
    el.onmousedown = (e) => e.preventDefault();   /* the selection stays */
    el.onclick = (e) => { const b = e.target.closest('[data-k]'); if (b) act(b.dataset.k); };
    const rects = r.getClientRects(), end = rects[rects.length - 1] || r.getBoundingClientRect();
    float(el, { left: end.right - 30, top: r.getBoundingClientRect().top, bottom: end.bottom }, 70, 32, true);
  }
  body.addEventListener('mouseup', () => setTimeout(pop, 0));
  body.addEventListener('keyup', (e) => { if (e.shiftKey || e.key === 'Shift' || mdv.querySelector('.mdpop')) pop(); });
  body.addEventListener('mousedown', () => { drop('.mdpop, .mdmenu'); });
  rd.addEventListener('scroll', () => drop('.mdpop, .mdmenu'));

  /* ---------------------------------------------- the styles */
  const caretIn = (el) => { body.focus(); const s = getSelection(), r = document.createRange(); r.selectNodeContents(el); r.collapse(false); s.removeAllRanges(); s.addRange(r); };
  const back = () => { if (!selRange() && V.range) { body.focus(); const s = getSelection(); s.removeAllRanges(); s.addRange(V.range); } return selRange(); };
  const blocksOf = (r) => { const A = top(r.startContainer, r.startOffset), Z = top(r.endContainer, r.endOffset), out = []; for (let e = A; e; e = e.nextElementSibling) { out.push(e); if (e === Z) break; } return out; };
  const retag = (el, tag) => { const n = document.createElement(tag); n.innerHTML = el.innerHTML || '<br>'; n._pre = el._pre; el.replaceWith(n); return n; };
  const plain = (el) => /^(P|H[1-6]|BLOCKQUOTE)$/.test(el.tagName) && !el._raw;
  function setLevel(n) {
    const r = back(), els = r ? blocksOf(r).filter(plain) : [];
    if (!els.length) return note('A list, a table or a code block has no level: put the cursor in a paragraph or a heading.');
    let last = null; for (const el of els) last = retag(el, n ? 'h' + n : 'p');
    note(''); caretIn(last); changed();
  }
  function setQuote() {
    const r = back(), els = r ? blocksOf(r).filter(plain) : [];
    if (!els.length) return;
    const on = els.every((e) => e.tagName === 'BLOCKQUOTE'); let last = null;
    for (const el of els) last = retag(el, on ? 'p' : 'blockquote');
    caretIn(last); changed();
  }
  /* A list of the blocks the selection runs over, one item a line; on a list of that kind already, back to paragraphs. */
  function setList(tag) {
    const r = back(), els = r ? blocksOf(r).filter((e) => !e._raw && e.tagName !== 'TEXTAREA') : [];
    if (!els.length) return;
    const items = (el) => (/^(UL|OL)$/.test(el.tagName) ? [...el.children].map((li) => li.innerHTML) : el.innerHTML.split(/<br\s*\/?>/i)).filter((x) => x.replace(/<br\s*\/?>/gi, '').trim());
    let last;
    if (els.length === 1 && els[0].tagName === tag) {
      last = els[0];
      for (const html of items(els[0])) { const para = document.createElement('p'); para.innerHTML = html; last.after(para); last = para; }
      if (last === els[0]) last = retag(els[0], 'p'); else els[0].remove();
    } else {
      last = document.createElement(tag.toLowerCase()); last._pre = els[0]._pre;
      last.innerHTML = els.flatMap(items).map((x) => `<li>${x}</li>`).join('') || '<li><br></li>';
      els[0].replaceWith(last); els.slice(1).forEach((e) => e.remove());
      last = last.lastElementChild;
    }
    caretIn(last); changed();
  }
  function setCode() {
    const r = back();
    if (!r || r.collapsed || top(r.startContainer, r.startOffset) !== top(r.endContainer, r.endOffset)) return note('Select some words in one block to make them code.');
    const c = document.createElement('code'); c.textContent = r.toString(); r.deleteContents(); r.insertNode(c);
    note(''); caretIn(c.parentNode === body ? c : top(c)); changed();
  }
  /* A link: its address is asked in a small card (no dialog of the system's: the desktop window has none). */
  function setLink() {
    const r = back();
    if (!r) return;
    const from = r.startContainer.nodeType === 1 ? r.startContainer : r.startContainer.parentElement, a = from.closest('a');
    if (!a && r.collapsed) return note('Select the words the link is on.');
    const keep = r.cloneRange(), c = document.createElement('div'); c.className = 'mdcard link';
    c.innerHTML = '<input type="url" placeholder="https://… then Enter" aria-label="The link\'s address">';
    closeCard(); drop('.mdpop, .mdmenu'); float(c, r.getBoundingClientRect(), 330, 44);
    const inp = c.querySelector('input'); inp.value = a && inBody(a) ? a.dataset.cite || a.dataset.path || a.getAttribute('href') || '' : ''; inp.focus();
    inp.onkeydown = (e) => {
      if (e.key === 'Escape') { e.stopPropagation(); c.remove(); body.focus(); return; }
      if (e.key !== 'Enter') return;
      e.preventDefault(); const to = inp.value.trim(); c.remove();
      if (a && inBody(a)) { if (to) { a.removeAttribute('data-cite'); a.removeAttribute('data-path'); a.setAttribute('href', to); } else a.replaceWith(...a.childNodes); }
      else if (to) { body.focus(); const s = getSelection(); s.removeAllRanges(); s.addRange(keep); document.execCommand('createLink', false, to); }
      changed();
    };
  }
  const STYLES = {
    b: () => { if (back()) { document.execCommand('bold'); changed(); } }, i: () => { if (back()) { document.execCommand('italic'); changed(); } },
    code: setCode, ul: () => setList('UL'), ol: () => setList('OL'), quote: setQuote, link: setLink,
  };
  /* What cannot be typed in as text is edited as Markdown, in place, until the cursor leaves it. */
  function rawEdit(el) {
    if (!V.writable) return;
    const ta = document.createElement('textarea'); ta.className = 'mdrawsrc'; ta.spellcheck = false;
    ta.value = el._src; ta.rows = Math.min(24, el._src.split('\n').length + 1);
    ta._raw = true; ta._src = el._src; ta._pre = el._pre; ta._md0 = el._md0; ta._after = el._after;
    el.replaceWith(ta); ta.focus();
    ta.oninput = (e) => { e.stopPropagation(); ta._src = ta.value; changed(); };
    ta.onkeydown = (e) => { e.stopPropagation(); if (e.key === 'Escape' || (e.key === 'Enter' && (e.metaKey || e.ctrlKey))) { e.preventDefault(); ta.blur(); } };
    ta.onblur = () => {
      if (!ta.isConnected) return;
      const same = ta.value === el._src, made = same ? [el] : mdBlocks(ta.value).map((b) => mdEl(b.text));
      if (made[0]) made[0]._pre = ta._pre;
      ta.replaceWith(...made); changed();
    };
  }

  /* ---------------------------------------------- the menu of a right click */
  function menu(e) {
    if (e.shiftKey || e.target.closest('textarea, input')) return;   /* the system's own menu */
    e.preventDefault(); drop('.mdpop, .mdmenu');
    let r = selRange();
    const rawEl = e.target.closest('.mdraw');
    if (!r || r.collapsed || rawEl) {   /* the place under the pointer */
      const at = document.caretRangeFromPoint ? document.caretRangeFromPoint(e.clientX, e.clientY) : (() => { const c = document.caretPositionFromPoint && document.caretPositionFromPoint(e.clientX, e.clientY); if (!c) return null; const x = document.createRange(); x.setStart(c.offsetNode, c.offset); return x; })();
      if (rawEl) { r = document.createRange(); r.selectNode(rawEl); }
      else if (at && inBody(at.startContainer)) r = at;
    }
    if (!r && top(e.target) && e.target !== body) { r = document.createRange(); r.selectNodeContents(top(e.target)); r.collapse(false); }   /* no place told: the block's end */
    if (!r) return;
    V.range = r.cloneRange();
    const picked = !r.collapsed && !rawEl, rect = picked ? r.getBoundingClientRect() : { left: e.clientX, right: e.clientX, top: e.clientY, bottom: e.clientY };
    const rows = [
      canEdit() ? ['edit', `${MDPIC.edit}<span>${picked ? 'Ask for an edit of this…' : rawEl ? 'Ask for an edit of this block…' : 'Ask for an edit here…'}</span><kbd>${HOT}+E</kbd>`] : null,
      ['annotate', `${MDPIC.note}<span>${picked ? 'Annotate this…' : 'Annotate here…'}</span><kbd>${HOT}+A</kbd>`],
      ...(!V.writable ? [] : rawEl ? [['-'], ['raw', '<span>Edit as Markdown</span>']] : [['-'],
        ['l0', '<span>Text</span>'], ['l1', '<span>Heading 1</span>'], ['l2', '<span>Heading 2</span>'], ['l3', '<span>Heading 3</span>'], ['-'],
        ['ul', '<span>Bulleted list</span>'], ['ol', '<span>Numbered list</span>'], ['quote', '<span>Quote</span>'],
        ...(picked ? [['-'], ['b', '<span>Bold</span>'], ['i', '<span>Italic</span>'], ['code', '<span>Code</span>'], ['link', '<span>Link…</span>']] : [])]),
    ].filter(Boolean);
    const m = document.createElement('div'); m.className = 'mdmenu'; m.setAttribute('role', 'menu');
    m.innerHTML = rows.map(([k, html]) => (k === '-' ? '<hr>' : `<button type="button" role="menuitem" data-k="${k}">${html}</button>`)).join('');
    m.onmousedown = (ev) => ev.preventDefault();
    m.onclick = (ev) => {
      const b = ev.target.closest('[data-k]'); if (!b) return;
      const k = b.dataset.k; m.remove();
      if (k === 'edit' || k === 'annotate') act(k, V.range, rect);
      else if (k === 'raw') rawEdit(rawEl);
      else if (/^l\d$/.test(k)) setLevel(+k[1]);
      else STYLES[k]();
    };
    float(m, rect, 230, rows.length * 27 + 12);
  }
  body.addEventListener('contextmenu', menu);
  body.addEventListener('dblclick', (e) => { const el = e.target.closest('.mdraw'); if (el && !e.target.closest('button, a')) rawEdit(el); });

  /* ---------------------------------------------- typing */
  body.addEventListener('focus', () => { try { document.execCommand('defaultParagraphSeparator', false, 'p'); document.execCommand('styleWithCSS', false, false); } catch (err) { /* the browser's own way */ } });
  body.addEventListener('keydown', (e) => {
    const hot = MAC ? e.ctrlKey && !e.metaKey && !e.altKey : e.altKey && !e.ctrlKey && !e.metaKey;
    if (hot && (e.code === 'KeyE' || e.code === 'KeyA')) { e.preventDefault(); act(e.code === 'KeyE' ? 'edit' : 'annotate'); }
    else if ((e.metaKey || e.ctrlKey) && !e.altKey && e.key.toLowerCase() === 's') { e.preventDefault(); save(); }
    else if (e.key === 'Escape') drop('.mdpop, .mdmenu');
  });
  body.addEventListener('input', (e) => {
    for (const c of [...body.childNodes]) {   /* words typed straight in the page get their paragraph */
      if (c.nodeType !== 3) continue;
      if (!c.nodeValue.trim()) { c.remove(); continue; }
      const para = document.createElement('p'); c.before(para); para.appendChild(c); caretIn(para);
    }
    if (e.inputType === 'insertText' && e.data === ' ') {   /* "# ", "- " or "1. " to start a line: a heading, a list */
      const s = getSelection(), el = s.rangeCount ? top(s.anchorNode, s.anchorOffset) : null;
      const m = el && el.tagName === 'P' && /^(#{1,6}|[-*]|1\.)[  ]$/.exec(el.textContent);
      if (m && m[1][0] === '#') { el.innerHTML = '<br>'; caretIn(retag(el, 'h' + m[1].length)); }
      else if (m) { const l = retag(el, m[1] === '1.' ? 'ol' : 'ul'); l.innerHTML = '<li><br></li>'; caretIn(l.firstChild); }
    }
    drop('.mdpop'); changed();
  });
  body.addEventListener('paste', (e) => {   /* words only: nothing of the page they come from */
    if (!V.writable || e.target.closest('textarea') || (e.clipboardData.files || []).length) return;
    e.preventDefault(); document.execCommand('insertText', false, e.clipboardData.getData('text/plain'));
  });
  $m('.mdlevel').onchange = (e) => { const n = +e.target.value; e.target.selectedIndex = 0; setLevel(n); };
  document.addEventListener('selectionchange', function keep() {   /* where the cursor was, for the bar's buttons */
    if (!box.isConnected) return document.removeEventListener('selectionchange', keep);
    const r = selRange(); if (r) V.range = r.cloneRange();
  });
  $m('.mdhead').onmousedown = (e) => { if (e.target.closest('button')) e.preventDefault(); };
  $m('.mdhead').onclick = (e) => guard(async () => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.s) return STYLES[b.dataset.s]();
    if (b.dataset.a === 'save') return save();
    if (b.dataset.a === 'undo' && V.before !== null) {
      const r = await api(`/ws/${wid}/files/read`, 'PUT', { path: V.path, text: V.before, stamp: (await fapi(wid, 'read', V.path)).stamp });
      V.stamp = r.stamp; take(V.before); V.before = null; delete FILES.drafts[V.path]; state();
    }
  });

  /* ---------------------------------------------- the notes, in the margin
     Each is level with its passage, found again in the text as it now stands (`find`): by its first line, else by
     its line number. The words it quotes are tinted (the CSS Custom Highlight API: the text is not touched). */
  const tidNow = () => (S.route.page === 'thread' && S.thread ? S.route.arg || '' : '');
  const KEY = () => `${wid}:${V.path || 'p:' + (p.id || p.title || '')}`;
  function mdKept() { try { return JSON.parse(localStorage.getItem('mdnotes') || '{}')[KEY()] || []; } catch (err) { return []; } }
  function mdKeep() {
    try {
      const all = JSON.parse(localStorage.getItem('mdnotes') || '{}'), mine = V.notes.filter((x) => x.state === 'sent').map(({ id, kind, said, anchor, tid, t, reply, live }) => ({ id, kind, said, anchor, tid, t, reply, live }));
      if (mine.length) all[KEY()] = mine; else delete all[KEY()];
      localStorage.setItem('mdnotes', JSON.stringify(all));
    } catch (err) { /* no storage: the notes live as long as the page */ }
  }
  function find(x) {
    const n = x.anchor, gap = n.kind === 'between', key = ((gap ? n.ctx : n.passage) || '').split('\n')[0].trim(), line = gap ? n.after : n.a;
    let best = null, d = Infinity;
    for (const el of body.children) {
      if (!el._a) continue;
      const far = (key && (el._md || '').split('\n').some((l) => l.trim() === key) ? 0 : 1e6) + Math.abs((gap ? el._b : el._a) - line);
      if (far < d) { d = far; best = el; }
    }
    return best;
  }
  function quoted(el, quote) {
    if (!quote || !el || el._raw) return null;
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), nodes = []; let full = '';
    while (walk.nextNode()) { nodes.push([walk.currentNode, full.length]); full += walk.currentNode.nodeValue; }
    full = full.replace(/\s/g, ' ');
    let i = full.indexOf(quote), len = quote.length;
    if (i < 0) { i = full.indexOf(quote.slice(0, 24)); len = full.length - i; }   /* it runs past this block: to its end */
    if (i < 0 || !nodes.length) return null;
    const at = (o) => { for (let k = nodes.length - 1; k >= 0; k--) if (nodes[k][1] <= o) return [nodes[k][0], Math.min(o - nodes[k][1], nodes[k][0].nodeValue.length)]; return [nodes[0][0], 0]; };
    const r = document.createRange(); r.setStart(...at(i)); r.setEnd(...at(i + len)); return r;
  }
  /* what shuffles for a note: the words it quotes, then every block of its passage; for a place, a line of letters there */
  function held(x) {
    const n = x.anchor, spans = [];
    if (n.kind === 'between') return { kind: 'between', el: x.el, after: n.after };
    let s = 0; if (x.range) { try { const t = document.createRange(); t.selectNodeContents(x.el); t.setEnd(x.range.startContainer, x.range.startOffset); s = t.toString().length; } catch (err) { s = 0; } }
    const k = Math.max(1, mdBlocks(n.passage || '').length);
    for (let el = x.el; el && spans.length < k; el = el.nextElementSibling) if (el._a) spans.push({ el, s: spans.length ? 0 : s, e: k === 1 && x.range ? s + x.range.toString().length : Infinity });
    return { kind: 'text', spans };
  }
  const paint = (name, ranges) => { try { if (ranges.length) CSS.highlights.set(name, new Highlight(...ranges)); else CSS.highlights.delete(name); } catch (err) { /* a browser without highlights: the notes are still level */ } };
  function place() {
    const layer = $m('.mdnotes'), y0 = $m('.mdpage').getBoundingClientRect().top; let floor = 0;
    [...layer.children].map((el) => {
      const x = V.notes[+el.dataset.i]; let y = 0;
      if (x && x.el && x.el.isConnected) { const r = x.el.getBoundingClientRect(), q = x.range && x.range.getClientRects()[0]; y = (q ? q.top : x.anchor.kind === 'between' && x.anchor.after ? r.bottom - 8 : r.top) - y0; }
      return [el, y];
    }).sort((a, b) => a[1] - b[1]).forEach(([el, y]) => { const t = Math.max(y - 3, floor); el.style.top = t + 'px'; floor = t + el.offsetHeight + 6; });
  }
  function drawNotes() {
    layout();
    const tid = tidNow(), msgs = tid ? S.thread.messages : [], n0 = V.notes.length; let kept = false;
    V.notes = V.notes.filter((x) => { const done = x.state === 'sent' && mdNoteDone(x.anchor, V.base); if (done && x.calm) x.calm(); return !done; });   /* its passage changed: done */
    for (const x of V.notes) {
      if (x.state === 'sent' && x.tid === tid) { const r = mdNoteReply(msgs, x.id); if (r && r !== x.reply) { x.reply = r; kept = true; } }
      x.el = find(x); x.range = quoted(x.el, x.anchor.kind === 'text' ? x.anchor.quote : '');
    }
    if (kept || V.notes.length !== n0) mdKeep();
    /* while the agent has a note (its turn runs, no answer yet), the passage shuffles and cannot be typed in: the owner
       and the agent never change the same place at once */
    for (const x of V.notes) {
      const on = x.state === 'sent' && !!x.live && !x.reply && !!x.el && (x.tid === tid ? S.thread.running || Date.now() < x.t + 8000 : Date.now() < x.t + 600000);
      if (on && (!x.calm || x.on !== x.el)) { if (x.calm) x.calm(); x.on = x.el; x.calm = shuffle(held(x)); }
      else if (!on && x.calm) { x.calm(); x.calm = null; }
    }
    paint('mdnote', V.notes.map((x) => x.range).filter(Boolean));
    const layer = $m('.mdnotes'), busy = !!tid && S.thread.running, who = typeof agentName === 'function' ? agentName() : 'Agent';
    $m('.mdpage').classList.toggle('withnotes', V.notes.length > 0);
    layer.innerHTML = V.notes.map((x, i) => {
      const draft = x.state === 'draft', says = draft ? 'With your next message' : x.reply ? '' : busy && x.tid === tid ? `${who} is on it…` : x.kind === 'edit' ? 'Edit asked' : 'Sent';
      return `<div class="mdnote ${x.state}${x.reply ? ' answered' : ''}" data-i="${i}" title="${esc(mdPlace(x.anchor))}"><div class="mdnsaid"><span>${esc(x.said)}</span>
        <button type="button" data-rm="${i}" aria-label="${draft ? 'Remove this note' : 'Resolve this note'}" title="${draft ? 'Remove it from the next message' : 'Resolve: take it out of the margin'}">${draft ? '&times;' : '&check;'}</button></div>
        ${x.reply ? `<div class="mdnreply"><b>${esc(who)}</b> ${esc(x.reply.replace(/\*\*|`/g, ''))}</div>` : ''}${says ? `<div class="mdnstate mu">${esc(says)}</div>` : ''}</div>`;
    }).join('');
    place();
  }
  const noteAt = (e) => { const el = e.target.closest && e.target.closest('.mdnote'); return el ? V.notes[+el.dataset.i] : null; };
  $m('.mdnotes').onmouseover = (e) => { const x = noteAt(e); body.querySelectorAll('.mdon').forEach((el) => el.classList.remove('mdon')); if (x && x.el && !mdv.querySelector('.mdcard')) x.el.classList.add('mdon'); };
  $m('.mdnotes').onmouseleave = () => { if (!mdv.querySelector('.mdcard')) body.querySelectorAll('.mdon').forEach((el) => el.classList.remove('mdon')); };
  $m('.mdnotes').onclick = (e) => {
    const rm = e.target.closest('[data-rm]'), x = noteAt(e);
    if (!rm) { if (x && x.el) x.el.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); return; }
    const [gone] = V.notes.splice(+rm.dataset.rm, 1), i = gone.f ? F.files.indexOf(gone.f.item) : -1;
    if (gone.calm) gone.calm();   /* one still waiting leaves the message box too */
    if (gone.state === 'draft' && i >= 0) { const [f] = F.files.splice(i, 1); if (f.preview) URL.revokeObjectURL(f.preview); drawFiles(); }
    body.querySelectorAll('.mdon').forEach((el) => el.classList.remove('mdon'));
    mdKeep(); drawNotes();
  };
  if (typeof ResizeObserver === 'function') new ResizeObserver(() => { if (box.isConnected) place(); }).observe(body);   /* the text moved: the notes follow */
  const sweep = setInterval(() => {
    if (!box.isConnected) return clearInterval(sweep);
    const tid = tidNow(), msgs = tid ? S.thread.messages : [];
    for (const x of V.notes) {
      if (x.state !== 'draft') continue;
      if (tid && mdNoteSent(msgs, x.id)) {   /* it left with a message: the agent has it, its passage shuffles (drawNotes) */
        Object.assign(x, { state: 'sent', live: true, tid, t: Date.now() }); V.until = Date.now() + 8000; mdKeep();
      } else if (x.f.item && !F.files.includes(x.f.item) && ++x.tries > 8) x.state = 'gone';   /* taken out of the message box */
    }
    V.notes = V.notes.filter((x) => x.state !== 'gone');
    for (const x of V.notes) if (x.live && x.state === 'sent' && x.tid === tid && !S.thread.running && Date.now() > x.t + 8000) { x.live = false; mdKeep(); }   /* the turn ended: the passage is the owner's again */
    const sent = V.notes.filter((x) => x.state === 'sent'), busy = Date.now() < V.until || (!!tid && S.thread.running);
    /* the agent may change the file for a note: look at it, often while it works, now and then after */
    if (V.path && !V.wait && !document.hidden && Date.now() - V.polled > (busy || V.late ? 2000 : sent.length ? 15000 : 6000)) refresh();   /* the text on screen is the file: looked at again, often while an agent works */
    const sig = V.notes.map((x) => x.id + x.state + (x.live ? 'L' : '') + (Date.now() < (x.t || 0) + 8000 ? 'r' : '') + (x.state === 'sent' && x.tid === tid ? mdNoteReply(msgs, x.id) : '')).join('|') + (tid && S.thread.running ? '+' : '');
    if (sig !== V.sig) { V.sig = sig; drawNotes(); }
  }, 700);
  /* the projector asks before it shows something else by itself: not while the owner is at work here */
  box.busy = () => box.isConnected && (!!mdv.querySelector('.mdcard, .mdrawsrc') || V.notes.some((x) => x.state === 'draft') || (V.writable && text() !== V.base) || mdv.contains(document.activeElement));
  load();
}
