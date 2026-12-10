'use strict';

/* ------------------------------------------------------------- find
   Cmd+F (Ctrl+F) searches the part of the screen the owner is in, not the whole page: the conversation, the
   projector, the knowledge base's list or its document, the file explorer or its editor, Principles, History…
   The part is the innermost one of SCOPES around what was last clicked or focused. The matches are painted
   with the CSS Custom Highlight API, which leaves the page's DOM alone (a redraw keeps them: they are found
   again). A text area is searched in its value; the code editor's highlighted copy is searched as text and its
   text area scrolled. The browser tab of the projector is another page: the desktop app searches it
   (findInPage); an HTML page projected runs in a sandbox, so the server adds a small script to it (framefind.js)
   that searches it on being asked by postMessage. Both are a `remote`. A new part becomes searchable on its own with
   a data-find attribute; a frame, with data-find-frame and that script. */
const SCOPES = ['[data-find]', '.ftree', '.fed', '.ktree', '.kpage > .page', '#projview', '#browserview', '#main'];
const FIND = { open: false, scope: '', q: '', hits: [], at: -1, last: null, browser: false, remote: null };

/* Where the owner was: the last click or focus, as a selector that still finds the part after a redraw. */
const findScopeOf = (el) => {
  if (!el || !el.closest) return '#main';
  if (el.closest('#projector')) return B.open && !B.cur ? '#browserview' : el.closest('.ftree, .fed') ? (el.closest('.ftree') ? '.ftree' : '.fed') : '#projview';
  const hit = el.closest(SCOPES.join(','));
  if (!hit) return '#main';
  if (hit.dataset.find !== undefined) return `[data-find="${CSS.escape(hit.dataset.find)}"]`;
  if (hit.id) return '#' + hit.id;
  return SCOPES.find((s) => hit.matches(s)) || '#main';
};
for (const t of ['pointerdown', 'focusin']) document.addEventListener(t, (e) => { if (!e.target.closest?.('#findbar')) FIND.last = e.target; }, true);

const findRoot = () => [...document.querySelectorAll(FIND.scope)].find((x) => x.checkVisibility()) || $('#main');

function findBar() {
  let bar = $('#findbar');
  if (bar) return bar;
  bar = document.createElement('div');
  bar.id = 'findbar'; bar.setAttribute('role', 'search');
  bar.innerHTML = `<input class="field" type="search" aria-label="Find" placeholder="Find" spellcheck="false" autocomplete="off">
    <span class="fcount mu" aria-live="polite"></span>
    <button type="button" data-find-go="-1" aria-label="Previous match" title="Previous (Shift+Enter)">↑</button>
    <button type="button" data-find-go="1" aria-label="Next match" title="Next (Enter)">↓</button>
    <button type="button" data-find-go="0" aria-label="Close" title="Close (Esc)">×</button>`;
  document.body.append(bar);
  const input = bar.querySelector('input');
  input.oninput = () => { FIND.q = input.value; findSearch(true); };
  input.onkeydown = (e) => {
    if (e.key === 'Enter') { e.preventDefault(); findStep(e.shiftKey ? -1 : 1); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); findClose(true); }
  };
  bar.onclick = (e) => { const b = e.target.closest('[data-find-go]'); if (!b) return; +b.dataset.findGo ? findStep(+b.dataset.findGo) : findClose(true); };
  return bar;
}

/* The bar sits at the top right of the part it searches; over the address bar for the browser, which the page cannot cover. */
function findPlace() {
  const bar = $('#findbar');
  if (!bar || !FIND.open) return;
  const r = (FIND.browser ? $('#browserbar') : findRoot()).getBoundingClientRect();
  const top = Math.max(r.top, 0) + (FIND.browser ? 0 : 6), right = Math.max(8, innerWidth - r.right + 8);
  bar.style.top = top + 'px'; bar.style.right = right + 'px';
  bar.classList.toggle('flat', FIND.browser);
}

/* What searches where the page cannot: the desktop app for its browser, the script of a projected page for it. */
const findFrame = () => findRoot().querySelector('iframe[data-find-frame]');
function findRemote() {
  if (FIND.browser) return {
    find: (q, fresh, forward) => DESK.browser.find?.(q, { findNext: fresh, forward }),
    stop: () => DESK.browser.unfind?.(),
  };
  const f = findFrame();
  const say = (m) => f.contentWindow?.postMessage({ swimFind: m }, '*');
  return f ? { frame: f, find: (q, fresh, forward) => say({ q, fresh, forward }), stop: () => say({ stop: true }) } : null;
}

function findOpen(scope) {
  if (FIND.open && scope !== FIND.scope) findClose(false);
  FIND.scope = scope; FIND.browser = scope === '#browserview' && !!DESK; FIND.open = true;
  FIND.remote = findRemote();
  const bar = findBar(), input = bar.querySelector('input');
  bar.hidden = false;
  findPlace();
  input.value = FIND.q;
  input.focus(); input.select();
  if (FIND.q) findSearch(false);
  else findCount();
}

function findClose(select) {
  if (!FIND.open) return;
  const cur = FIND.hits[FIND.at];
  FIND.open = false;
  $('#findbar').hidden = true;
  CSS.highlights?.delete('find'); CSS.highlights?.delete('find-now');
  if (FIND.remote) FIND.remote.stop();
  else if (select && cur) {   /* as a browser does: what was found stays selected */
    if (cur.ta) { cur.ta.focus(); cur.ta.setSelectionRange(cur.i, cur.i + FIND.q.length); }
    else if (!cur.range.startContainer.parentElement?.closest('.fwrap')) { const s = getSelection(); s.removeAllRanges(); s.addRange(cur.range); }
  }
  FIND.hits = []; FIND.at = -1;
  if (select && !cur && FIND.last?.isConnected) FIND.last.focus?.({ preventScroll: true });
}

/* Every match in the part, in reading order: ranges over its text, and offsets in its text areas. */
function findCollect(root, q) {
  const hits = [], needle = q.toLowerCase();
  let text = '', nodes = [];
  const flush = () => {
    const low = text.toLowerCase();
    for (let i = low.indexOf(needle); i >= 0 && needle; i = low.indexOf(needle, i + needle.length)) {
      const range = document.createRange();
      const at = (off, end) => { for (const n of nodes) if (off < n.start + n.node.length + (end ? 1 : 0)) return [n.node, off - n.start]; const l = nodes[nodes.length - 1]; return [l.node, l.node.length]; };
      const [a, ao] = at(i, false), [b, bo] = at(i + needle.length, true);
      range.setStart(a, ao); range.setEnd(b, bo);
      hits.push({ range });
    }
    text = ''; nodes = [];
  };
  const skip = (el) => !el || el.closest('#findbar, script, style, textarea, .fgut') || !el.checkVisibility();
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    if (n.nodeType === 1) {
      if (n.tagName === 'TEXTAREA' && !n.closest('.fwrap') && n.checkVisibility() && !skip(n.parentElement)) {
        flush();
        const low = n.value.toLowerCase();
        for (let i = low.indexOf(needle); i >= 0 && needle; i = low.indexOf(needle, i + needle.length)) hits.push({ ta: n, i });
      }
      continue;
    }
    if (!n.length || skip(n.parentElement)) continue;
    nodes.push({ node: n, start: text.length });
    text += n.data;
  }
  flush();
  return hits;
}

function findCount(text) {
  const c = $('#findbar .fcount');
  if (!c) return;
  c.textContent = text !== undefined ? text : !FIND.q ? '' : FIND.hits.length ? `${FIND.at + 1} of ${FIND.hits.length}` : 'No match';
}

function findPaint() {
  if (!CSS.highlights) return;
  const ranges = FIND.hits.filter((h) => h.range).map((h) => h.range), now = FIND.hits[FIND.at];
  CSS.highlights.set('find', new Highlight(...ranges));
  CSS.highlights.set('find-now', now && now.range ? new Highlight(now.range) : new Highlight());
}

/* A text area's line, measured on a copy of it laid out the same way. */
function findTaTop(ta, i) {
  const cs = getComputedStyle(ta), m = document.createElement('div'), mark = document.createElement('span');
  for (const p of ['font', 'letterSpacing', 'wordSpacing', 'lineHeight', 'padding', 'border', 'boxSizing', 'tabSize', 'textIndent']) m.style[p] = cs[p];
  Object.assign(m.style, { position: 'absolute', visibility: 'hidden', top: '0', left: '-9999px', width: ta.clientWidth + 'px', whiteSpace: 'pre-wrap', overflowWrap: 'break-word' });
  m.textContent = ta.value.slice(0, i);
  mark.textContent = '|'; m.append(mark);
  document.body.append(m);
  const y = mark.offsetTop;
  m.remove();
  return y;
}

function findReveal(hit) {
  if (!hit) return;
  if (hit.ta) {
    hit.ta.scrollIntoView({ block: 'nearest' });
    hit.ta.scrollTop = Math.max(0, findTaTop(hit.ta, hit.i) - hit.ta.clientHeight / 3);
    return;
  }
  const r = hit.range.getBoundingClientRect(), wrap = hit.range.startContainer.parentElement?.closest('.fwrap');
  if (wrap) {   /* the code editor: its text area scrolls, the copy follows */
    const ta = wrap.querySelector('textarea'), t = ta.getBoundingClientRect();
    if (r.top < t.top || r.bottom > t.bottom) ta.scrollTop += r.top - t.top - ta.clientHeight / 3;
    if (r.left < t.left || r.right > t.right) ta.scrollLeft += r.left - t.left - ta.clientWidth / 2;
    return;
  }
  const box = findRoot().getBoundingClientRect();
  if (r.top < box.top + 40 || r.bottom > Math.min(box.bottom, innerHeight)) hit.range.startContainer.parentElement.scrollIntoView({ block: 'center', inline: 'nearest' });
}

/* fresh: the words changed, start again from the first match after where the owner is reading. */
function findSearch(fresh) {
  if (FIND.remote) {
    if (!FIND.q) { FIND.remote.stop(); return findCount(''); }
    return FIND.remote.find(FIND.q, true, true);
  }
  const before = FIND.hits[FIND.at];
  FIND.hits = FIND.q ? findCollect(findRoot(), FIND.q) : [];
  if (!FIND.hits.length) FIND.at = -1;
  else if (fresh) {
    const top = findRoot().getBoundingClientRect().top;   /* the first one on screen or below it */
    const i = FIND.hits.findIndex((h) => (h.ta || h.range).getBoundingClientRect().bottom >= top);
    FIND.at = i < 0 ? 0 : i;
  } else FIND.at = Math.min(Math.max(FIND.at, 0), FIND.hits.length - 1);
  findPaint(); findCount();
  if (fresh || !before) findReveal(FIND.hits[FIND.at]);
}

function findStep(d) {
  if (!FIND.q) return;
  if (FIND.remote) return FIND.remote.find(FIND.q, false, d > 0);
  if (!FIND.hits.length) return findSearch(true);
  FIND.at = (FIND.at + d + FIND.hits.length) % FIND.hits.length;
  findPaint(); findCount(); findReveal(FIND.hits[FIND.at]);
}

/* The page redraws as things change (pulse): the matches are found again, the current one kept by its place. */
let findLater = 0;
new MutationObserver((list) => {
  if (!FIND.open || FIND.remote || !FIND.q || list.every((m) => m.target.closest?.('#findbar') || m.target.parentElement?.closest('#findbar'))) return;
  clearTimeout(findLater);
  findLater = setTimeout(() => findSearch(false), 150);
}).observe(document.body, { childList: true, subtree: true, characterData: true });
addEventListener('resize', findPlace);
document.addEventListener('scroll', findPlace, true);
addEventListener('hashchange', () => { if (FIND.open) findClose(false); });

/* Cmd+F on a Mac, Ctrl+F elsewhere; Ctrl+F on a Mac too, but in a text field it stays the field's (forward one letter).
   Cmd+G and Shift+Cmd+G go to the next and previous match. */
window.addEventListener('keydown', (e) => {
  if (e.altKey || e.isComposing || (e.code !== 'KeyF' && e.code !== 'KeyG')) return;
  const cmd = MAC ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey;
  const ctrl = MAC && e.ctrlKey && !e.metaKey && !e.shiftKey && !inField();
  if (e.code === 'KeyG') {
    if (!cmd || !FIND.open) return;
    e.preventDefault(); e.stopPropagation();
    return findStep(e.shiftKey ? -1 : 1);
  }
  if (!(cmd && !e.shiftKey) && !ctrl) return;
  if (inTerm()) return;   /* a terminal keeps its keys */
  e.preventDefault(); e.stopPropagation();
  if (!e.repeat) findOpen(findScopeOf(FIND.last || document.activeElement));
}, true);

if (DESK && DESK.browser.onFound) {
  DESK.browser.onFound((r) => { if (FIND.open && FIND.browser) findCount(r.matches ? `${r.active} of ${r.matches}` : 'No match'); });
  DESK.browser.onFindKey?.(() => findOpen('#browserview'));   /* Cmd+F pressed in the browser itself */
}

/* A projected page answers with its count, and passes on Cmd+F and Cmd+G pressed in it (framefind.js). */
addEventListener('message', (e) => {
  const m = e.data && e.data.swimFrame, f = m && [...document.querySelectorAll('iframe[data-find-frame]')].find((x) => x.contentWindow === e.source);
  if (!f) return;
  if (m.found) { if (FIND.open && FIND.remote?.frame === f) findCount(m.found.matches ? `${m.found.active} of ${m.found.matches}` : 'No match'); }
  else if (m.key === 'find') { FIND.last = f; findOpen(findScopeOf(f)); }
  else if (FIND.open && FIND.remote?.frame === f) findStep(m.key === 'prev' ? -1 : 1);
});
