/* The right click's menu, as a browser gives it: what is under the pointer decides the entries (a link, an image, a
   video, a field, selected text, the page itself). Pure: it gets Electron's `params` and the actions it may call (`act`),
   and gives back a menu template. main.js builds it and does the actions.

   `act` holds, all optional but `copyText`:
     open(url)            the address in the pane (or Swim's browser, from a Swim window)
     openOut(url)         a list of entries that open the address elsewhere (the owner's browsers), or none
     copyText(text)
     search(text)         the words searched on the web, in the pane
     download(url)        saved to a file the owner picks
     copyImage(x, y)
     edit(name)           undo, redo, cut, copy, paste, pasteAndMatchStyle, selectAll, delete
     spell(word)          the misspelt word replaced
     back(), forward(), reload(), print(), savePage()
     inspect(x, y)        the developer tools, at the element
   `state`: { inPane, canBack, canForward, pageURL } */
'use strict';

const web = (url) => /^https?:\/\//i.test(url || '');
const sep = { type: 'separator' };
const short = (text, n = 30) => { const t = String(text).replace(/\s+/g, ' ').trim(); return t.length > n ? t.slice(0, n - 1) + '…' : t; };

/* Separators only between non-empty sections. */
function join(sections) {
  const out = [];
  for (const s of sections) { if (!s || !s.length) continue; if (out.length) out.push(sep); out.push(...s); }
  return out;
}

function build(params, act, state = {}) {
  const p = params || {}, inPane = !!state.inPane, has = (k) => typeof act[k] === 'function';
  const sections = [];
  const link = web(p.linkURL) ? p.linkURL : '';
  const src = web(p.srcURL) ? p.srcURL : '';
  const kind = p.mediaType || 'none';

  if (link) {
    const s = [];
    if (has('open')) s.push({ label: inPane ? 'Open link' : "Open in Swim's browser", click: () => act.open(link) });
    const out = has('openOut') ? act.openOut(link) : [];
    if (out && out.length) {
      if (inPane) s.push({ label: 'Open link in', submenu: out });
      else s.push(sep, ...out, sep);   /* in a Swim window, the browsers are the menu, as before */
    }
    s.push({ label: 'Copy link address', click: () => act.copyText(link) });
    if (inPane && has('download')) s.push({ label: 'Save link as…', click: () => act.download(link) });
    sections.push(s.filter((x, i) => !(x.type === 'separator' && (i === 0 || (s[i - 1] && s[i - 1].type === 'separator')))));
  }

  if (src && kind === 'image') {
    const s = [];
    if (inPane && has('open')) s.push({ label: 'Open image', click: () => act.open(src) });
    if (has('copyImage')) s.push({ label: 'Copy image', click: () => act.copyImage(p.x, p.y) });
    s.push({ label: 'Copy image address', click: () => act.copyText(src) });
    if (has('download')) s.push({ label: 'Save image as…', click: () => act.download(src) });
    sections.push(s);
  } else if (src && (kind === 'video' || kind === 'audio')) {
    const what = kind === 'video' ? 'video' : 'audio';
    const s = [];
    if (inPane && has('open')) s.push({ label: `Open ${what}`, click: () => act.open(src) });
    s.push({ label: `Copy ${what} address`, click: () => act.copyText(src) });
    if (has('download')) s.push({ label: `Save ${what} as…`, click: () => act.download(src) });
    sections.push(s);
  }

  const words = String(p.selectionText || '').trim();
  if (p.isEditable) {
    const f = p.editFlags || {}, e = (name) => () => act.edit(name);
    const spell = [];
    if (p.misspelledWord && has('spell')) {
      for (const w of (p.dictionarySuggestions || []).slice(0, 5)) spell.push({ label: w, click: () => act.spell(w) });
      if (!spell.length) spell.push({ label: 'No suggestions', enabled: false });
    }
    sections.push(spell);
    sections.push([
      { label: 'Undo', enabled: f.canUndo !== false, click: e('undo') },
      { label: 'Redo', enabled: f.canRedo !== false, click: e('redo') },
    ]);
    sections.push([
      { label: 'Cut', enabled: f.canCut !== false, click: e('cut') },
      { label: 'Copy', enabled: f.canCopy !== false, click: e('copy') },
      { label: 'Paste', enabled: f.canPaste !== false, click: e('paste') },
      { label: 'Paste and match style', enabled: f.canPaste !== false, click: e('pasteAndMatchStyle') },
      { label: 'Select all', enabled: f.canSelectAll !== false, click: e('selectAll') },
    ]);
  } else if (words) {
    const s = [{ label: 'Copy', click: () => (has('edit') ? act.edit('copy') : act.copyText(words)) }];
    if (has('search')) s.push({ label: `Search the web for “${short(words)}”`, click: () => act.search(words) });
    sections.push(s);
  }

  /* On the page itself (nothing else under the pointer), in the pane: what a browser's page menu holds. */
  if (inPane && !link && !src && !p.isEditable && !words) {
    const s = [];
    if (has('back')) s.push({ label: 'Back', enabled: !!state.canBack, click: () => act.back() });
    if (has('forward')) s.push({ label: 'Forward', enabled: !!state.canForward, click: () => act.forward() });
    if (has('reload')) s.push({ label: 'Reload', click: () => act.reload() });
    sections.push(s);
    const page = web(state.pageURL) ? state.pageURL : '';
    const t = [];
    if (page) t.push({ label: 'Copy page address', click: () => act.copyText(page) });
    const out = page && has('openOut') ? act.openOut(page) : [];
    if (out && out.length) t.push({ label: 'Open page in', submenu: out });
    if (has('savePage')) t.push({ label: 'Save page as…', click: () => act.savePage() });
    if (has('print')) t.push({ label: 'Print…', click: () => act.print() });
    if (has('edit')) t.push({ label: 'Select all', click: () => act.edit('selectAll') });
    sections.push(t);
  }

  if (inPane && has('inspect')) sections.push([{ label: 'Inspect', click: () => act.inspect(p.x, p.y) }]);
  return join(sections);
}

module.exports = { build, join, short };
