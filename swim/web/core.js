/* Swim web app, split by section: one file each, loaded in order by index.html, sharing one scope. No build step. */
'use strict';
/* A window opened before the rename. Only when missing: the desktop app's own swimDesktop is read only, and assigning it
   throws in strict mode, which would stop every script after this one. */
if (!window.swimDesktop && window.swarmyDesktop) window.swimDesktop = window.swarmyDesktop;   // legacy-name

const $ = (sel, el = document) => el.querySelector(sel);
/* A strip that scrolls sideways only (the dock's bar, the projector's tabs): a mouse's wheel turns up and down, so its
   turn scrolls the strip across. A trackpad's sideways swipe (deltaX), or a strip with nothing hidden, is left alone. */
function wheelSideways(el) {
  el.addEventListener('wheel', (e) => {
    if (e.ctrlKey || Math.abs(e.deltaX) >= Math.abs(e.deltaY) || el.scrollWidth <= el.clientWidth) return;
    e.preventDefault();
    el.scrollLeft += e.deltaMode === 1 ? e.deltaY * 16 : e.deltaMode === 2 ? e.deltaY * el.clientWidth : e.deltaY;
  }, { passive: false });
}
/* A sign-in page opens in the owner's own browser: in the desktop app, not in its pane. A desktop app started before
   it knew how (its window outlives a page reload) refuses, and the page opens in its pane rather than not at all. */
const outside = (url, via) => {
  const open = () => window.open(url, '_blank', 'noopener');
  const asked = window.swimDesktop?.browser?.outside?.(url, via);
  if (!asked || !asked.then) return open();
  asked.catch(open);
};
/* The desktop app's menu of the owner's browsers and profiles, for a ▾ beside a button that opens a sign-in.
   Answers the choice to hand to outside(), or null. Only where the desktop app knows how (choosesBrowser). The page
   loads the desktop app's newest preload on each reload, but its main process stays the one it started with: one
   older than the menu has no handler, and says so rather than doing nothing. */
const choosesBrowser = () => !!window.swimDesktop?.browser?.choose;
const chooseBrowser = () => window.swimDesktop.browser.choose().catch(() => {
  throw new Error('The desktop app is older than this menu: quit it (Cmd+Q, or Quit Swim in the menu bar icon) and open it again.');
});
const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
/* An overlay: a modal, a take-over, the screensaver. It is a <dialog> opened with showModal(), so the browser puts it in
   its top layer: above the whole page with no z-index, the last one opened on top, the page behind unreachable. Every
   overlay comes from here (`overlay('mailmodal')`); a plain fixed div is not one, and the projector's browser, a view
   the desktop window draws above the page, is put away only for what is in the top layer (COVERS, projector.js).
   `{ modal: false }` makes a popover instead: in the top layer too, but the page stays usable (the attachments above the
   message box). An overlay already on screen is handed back as it is. It goes with .remove(); Escape is each one's own. */
function overlay(id, { cls = '', modal = true } = {}) {
  let el = id && document.getElementById(id);
  if (el) return el;
  el = document.createElement('dialog');
  if (id) el.id = id;
  el.className = ('overlay ' + cls).trim();
  if (!modal) el.popover = 'manual';
  /* Escape is not the browser's: each overlay says what it does (most close, the guardian does not). */
  el.addEventListener('cancel', (e) => e.preventDefault());
  /* the browser may still close it (Escape pressed twice): an overlay leaves only by .remove(), so it opens again */
  el.addEventListener('close', () => { if (el.isConnected) el.showModal(); });
  document.body.appendChild(el);
  if (modal) el.showModal(); else el.showPopover();
  return el;
}
const S = { workspaces: [], modes: [], auth: {}, dark: localStorage.getItem('mode') !== 'light', tlist: localStorage.getItem('tlist') === '1',
  tall: localStorage.getItem('tlistall') === '1', route: {}, last: '' };   /* tall: the thread list shows the 20 most recent, not only the active ones */

/* What each GET last answered, so a page can draw at once from it and then ask again (stale, then fresh): going back
   to a workspace's Home or a thread shows it as it was left, with no wait on the server. The newest few dozen kept. */
const ANSWERS = new Map();
const keptAnswer = (path) => ANSWERS.get(path);
async function api(path, method = 'GET', body) {
  if (typeof acrossVia === 'function') body = acrossVia(path, method, body, acrossSeat(S.thread));   /* sent from Zero's view of a project's thread (across.js) */
  const res = await fetch('/api' + path, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-Swim': '1' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  /* FastAPI's validation errors come as a list of objects: say what each one is about */
  const why = Array.isArray(data.detail) ? data.detail.map((d) => `${(d.loc || []).slice(1).join('.')}: ${d.msg}`).join('; ')
    : data.detail && typeof data.detail === 'object' ? JSON.stringify(data.detail) : data.detail;
  if (!res.ok) throw Object.assign(new Error(why || res.statusText), { status: res.status, data });
  if (method === 'GET') { ANSWERS.delete(path); ANSWERS.set(path, data); if (ANSWERS.size > 40) ANSWERS.delete(ANSWERS.keys().next().value); }
  return data;
}

/* ------------------------------------------------------------------ theme
   One palette per workspace colour, as in design/Main.dc.html (theme2). */
const h2r = (hex) => { const n = parseInt(hex.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
const css = (c) => `rgb(${c.map(Math.round).join(', ')})`;
const WHITE = [255, 255, 255], BLACK = [0, 0, 0];
function lum(c) {
  const ch = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2]);
}
function hueOf(c) {
  const r = c[0] / 255, g = c[1] / 255, b = c[2] / 255, mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
  if (d === 0) return 0;
  const h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return (h * 60 + 360) % 360;
}
function hsl2rgb(h, s, l) {
  const a = s * Math.min(l, 1 - l);
  const f = (n) => { const k = (n + h / 30) % 12; return (l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1))) * 255; };
  return [f(0), f(8), f(4)];
}
function accents(colour) {
  if (!colour) return { light: '#111111', dark: '#F2F2F2', pure: null, on: null };
  const A = h2r(colour);
  let t = 0, lt = A, dk = A;
  while (lum(lt) > 0.15 && t < 1) { t += 0.05; lt = mix(A, BLACK, t); }
  t = 0;
  while (lum(dk) < 0.3 && t < 1) { t += 0.05; dk = mix(A, WHITE, t); }
  return { light: css(lt), dark: css(dk), pure: colour, on: lum(A) > 0.18 ? css(mix(A, BLACK, 0.86)) : '#FFFFFF' };
}
/* The colour of a hue at a given luminance, so that every hue carries the same visual weight. */
function tone(h, s, y) {
  let lo = 0, hi = 1;
  for (let i = 0; i < 14; i++) { const l = (lo + hi) / 2; if (lum(hsl2rgb(h, s, l)) < y) lo = l; else hi = l; }
  return hsl2rgb(h, s, (lo + hi) / 2);
}
const accent = (colour) => accents(colour)[S.dark ? 'dark' : 'light'];
const pureOf = (colour) => accents(colour).pure || (S.dark ? '#F2F2F2' : '#111111');
const onPureOf = (colour) => accents(colour).on || (S.dark ? '#111111' : '#FFFFFF');
/* A workspace's palette, as CSS variables: { '--bg': '#…', … }. Zero's is the one with no colour. */
function themeOf(colour) {
  const A = colour ? h2r(colour) : [138, 138, 138];
  const B = colour ? hsl2rgb((hueOf(A) + 172) % 360, 0.53, 0.17) : [43, 43, 43];
  const ramp = (t) => mix(A, B, t);
  let T;
  if (S.dark) {
    const bg = mix(B, BLACK, 0.5);
    T = { bg, frame: mix(bg, ramp(0.55), 0.6), fg: mix(A, WHITE, 0.84), soft: mix(A, WHITE, 0.68),
      mu: mix(mix(A, WHITE, 0.55), ramp(0.6), 0.3), line: mix(bg, ramp(0.6), 0.35), tint: mix(bg, A, 0.24),
      faint: mix(ramp(0.5), WHITE, 0.12) };
  } else {
    const bg = mix(mix(WHITE, A, 0.045), B, 0.02);
    T = { bg, frame: mix(WHITE, ramp(0.45), 0.42), fg: mix(B, BLACK, 0.3), soft: mix(B, WHITE, 0.12),
      mu: mix(B, WHITE, 0.3), line: mix(WHITE, ramp(0.5), 0.2), tint: mix(WHITE, A, 0.15),
      faint: mix(WHITE, ramp(0.5), 0.5) };
  }
  /* Two adverse colours per palette, for destructive actions. Hard: cannot be undone. Soft: can be.
     The palette runs between the main hue and its opposite, so the adverse hue sits square to
     both, as far from the scheme as a hue can be. Of the two square hues it never takes a yellow or
     a green, which turn muddy when deepened and read as "safe"; if both are free it takes the
     warmer one. Its lightness is set by luminance, not by number, so it weighs
     the same in every palette: bright enough on the dark background, deep enough on the light one. */
  let ah = 4;
  if (colour) {
    const warm = (h) => Math.abs(((h - 15 + 540) % 360) - 180) + (h > 45 && h < 175 ? 360 : 0), a = (hueOf(A) + 90) % 360, b = (hueOf(A) + 270) % 360;
    ah = warm(a) <= warm(b) ? a : b;
  }
  T.adv = S.dark ? tone(ah, 0.9, 0.34) : tone(ah, 0.8, 0.15);
  T.advsoft = mix(S.dark ? tone(ah, 0.45, 0.4) : tone(ah, 0.4, 0.2), T.mu, 0.25);
  const vars = {};
  for (const k in T) vars['--' + k] = css(T[k]);
  return { ...vars, '--ac': accent(colour), '--fill': pureOf(colour), '--onfill': onPureOf(colour) };
}
function applyTheme(colour) {
  const root = document.documentElement.style, vars = themeOf(colour);
  for (const k in vars) root.setProperty(k, vars[k]);
}

/* Light or dark is one choice for every window of Swim: switched in one, the others (the exposed projector) follow. */
window.addEventListener('storage', (e) => {
  if (e.key !== 'mode' || S.dark === (e.newValue !== 'light')) return;
  S.dark = e.newValue !== 'light';
  if (S.route) chrome();
});

/* --------------------------------------------------------------- helpers */
/* Text that reads as a file or a folder's path (`swim/web/core.js:115`, `.env`, `~/notes/`): md() marks it, and
   files.js makes it a link to open in the projector once the server says it leads somewhere. */
const PATHY = /^(~\/|\.{1,2}\/|\/)?[\w.@+-]+(\/[\w.@+ -]+)*\/?(:\d+(:\d+)?)?$/;
const isPath = (s) => PATHY.test(s) && !/^[\d.]+$/.test(s) && !/^\.+$/.test(s)
  && (s.includes('/') || /^\.[\w-]/.test(s) || /\.[A-Za-z]\w{0,7}(:\d+)*$/.test(s));
const pathCode = (s) => isPath(s.replace(/&amp;/g, '&')) ? `<code class="fpath" data-path="${s}">${s}</code>` : `<code>${s}</code>`;
function md(src) {
  const inline = (s) => esc(s)
    .replace(/`([^`]+)`/g, (_, c) => pathCode(c))
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[\s(])\*([^*\s](?:[^*]*[^*\s])?)\*(?=[\s.,;:!?)]|$)/g, '$1<em>$2</em>')   /* *italic*, between spaces */
    .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/\[([^\]]+)\]\((swim:[^)\s]+)\)/g, '<a class="cite" href="#" data-cite="$2" title="Read the passage">$1</a>')   /* a pointer to a source (sources.js) */
    .replace(/\[([^\]]+)\]\(([^)\s<>]+)\)/g, (all, label, to) => isPath(to) ? `<a class="fpath" href="#" data-path="${to}">${label}</a>` : all);   /* a link to a file */
  /* The cells of a table row. A pipe after a backslash is part of the cell. */
  const cells = (l) => l.trim().replace(/^\|/, '').replace(/(?<!\\)\|$/, '').split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, '|'));
  const out = [];
  const lines = String(src).split('\n');
  let para = [], list = null;
  const flush = () => {
    if (para.length) { out.push('<p>' + para.map(inline).join('<br>') + '</p>'); para = []; }
    if (list) { out.push(`<${list.tag}>` + list.items.map((i) => '<li>' + inline(i) + '</li>').join('') + `</${list.tag}>`); list = null; }
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.trim().startsWith('```')) {
      flush();
      const code = [];
      const [lang, ...title] = line.trim().slice(3).trim().split(/\s+/);
      while (++i < lines.length && !lines[i].trim().startsWith('```')) code.push(lines[i]);
      const whole = i < lines.length;
      const fig = typeof figure === 'function' && whole ? figure(lang, code.join('\n'), title.join(' ')) : null;   /* a drawing (figures.js), once its block is whole */
      const post = !fig && lang === 'post' && typeof postCard === 'function' && whole ? postCard(code.join('\n'), title.join(' ')) : null;   /* a text to publish, edited in place (post.js) */
      out.push(fig || post || (typeof codeBlock === 'function' ? codeBlock(lang, code.join('\n')) : '<pre><code>' + esc(code.join('\n')) + '</code></pre>'));   /* with Copy and Play (codeblock.js) */
      continue;
    }
    /* A table: a row of cells, then a row of dashes. It runs until a line with no pipe. */
    if (line.includes('|') && i + 1 < lines.length && /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(lines[i + 1]) && lines[i + 1].includes('|')) {
      flush();
      const align = cells(lines[i + 1]).map((c) => (c.endsWith(':') ? (c.startsWith(':') ? 'center' : 'right') : ''));
      const row = (l, tag) => '<tr>' + cells(l).map((c, n) => `<${tag}${align[n] ? ` style="text-align:${align[n]}"` : ''}>${inline(c)}</${tag}>`).join('') + '</tr>';
      const head = row(line, 'th'), body = [];
      for (i++; i + 1 < lines.length && lines[i + 1].trim() && lines[i + 1].includes('|'); i++) body.push(row(lines[i + 1], 'td'));
      out.push(`<div class="table"><table><thead>${head}</thead><tbody>${body.join('')}</tbody></table></div>`);
      continue;
    }
    /* A quote: the lines that start with ">", drawn as Markdown of their own. */
    if (/^\s*>/.test(line)) {
      flush();
      const quoted = [];
      for (; i < lines.length && /^\s*>/.test(lines[i]); i++) quoted.push(lines[i].replace(/^\s*>\s?/, ''));
      i--;
      out.push('<blockquote>' + md(quoted.join('\n')) + '</blockquote>');
      continue;
    }
    const h = line.match(/^#{1,6}\s+(.*)$/), li = line.match(/^\s*([-*]|\d+\.)\s+(.*)$/);
    if (h) { flush(); out.push('<h3>' + inline(h[1]) + '</h3>'); }
    else if (li) {
      const tag = /\d/.test(li[1]) ? 'ol' : 'ul';
      if (para.length || (list && list.tag !== tag)) flush();
      list = list || { tag, items: [] };
      list.items.push(li[2]);
    }
    else if (!line.trim()) flush();
    else if (list && /^\s+\S/.test(line)) list.items[list.items.length - 1] += ' ' + line.trim();
    else { if (list) flush(); para.push(line); }
  }
  flush();
  return out.join('');
}
function when(iso, long) {
  const d = new Date(iso), now = new Date();
  const hm = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
  const days = Math.round((new Date(now.toDateString()) - new Date(d.toDateString())) / 864e5);
  if (days === 0) return hm;
  const day = days === 1 ? 'Yesterday' : days < 7 ? d.toLocaleDateString([], { weekday: 'short' }) : d.toLocaleDateString([], { day: 'numeric', month: 'short' });
  return long ? `${day} ${hm}` : day;
}
const hour = (iso) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
const isToday = (iso) => new Date(iso).toDateString() === new Date().toDateString();
/* Each workspace remembers the page it was left on, and each page where it was scrolled: switching to
   another workspace and back lands where the owner was. Going to a workspace from inside it opens its inbox.
   A workspace not visited for a day opens on its dashboard instead (dashboard.js), and the dashboard is never
   the page remembered: otherwise a workspace opens on Home. */
const WHERE = JSON.parse(sessionStorage.getItem('where') || '{}'), SCROLL = {};
const go = (hash) => {
  const w = /^#\/w\/([^/]+)$/.exec(hash);
  if (w && w[1] !== seatId()) hash = stale(w[1]) ? `${hash}/dashboard` : WHERE[w[1]] || hash;
  location.hash = hash;
};
const ws = () => S.workspaces.find((w) => w.id === S.route.wid);
/* What the workspace's main agent is called (its Preferences; by default its name ending in -y). */
const agentName = (w = ws()) => (w && w.agent_name) || 'Main';
const base = () => `#/w/${S.route.wid}`;
/* Where the owner sits: the workspace whose bar, rail and lists show. It is the one of the page, but for a thread Zero
   started in a project, read from Zero (`seat`, across.js): its data is the project's, the page around it Zero's. */
const seatId = () => S.route.seat || S.route.wid;
const seated = () => S.workspaces.find((w) => w.id === seatId());
const home = () => `#/w/${seatId()}`;
/* Back, from a thread or a mail: the tab of the workspace's home it was opened from (`LISTED`, kept by the router at each
   visit of one), else Threads for a thread and Messages for a mail (one opened from a link, a reload, the quick bar). */
const LISTED = JSON.parse(sessionStorage.getItem('listed') || '{}');
const TAB_NAMES = { '': 'Home', dashboard: 'Dashboard', threads: 'Threads', messages: 'Messages', archived: 'Archived', history: 'History' };
function backTo(fallback = 'threads') {
  const at = LISTED[seatId()], tab = at && at.startsWith(home()) ? at.slice(home().length + 1) : fallback;
  return { go: `${home()}${tab ? '/' + tab : ''}`, name: TAB_NAMES[tab] || seated().name };
}
/* The address of a thread of a list: one kept in a project and listed in Zero opens from Zero. */
const threadAt = (t) => (t.across ? acrossHash({ workspace: t.across.workspace, id: t.id }) : `${home()}/t/${t.id}`);
/* A box grows with its text up to 40% of the window, and scrolls only past that: a scrollbar while it still grows
   would only be a pixel's rounding (a line of 22.5px measured as 22). */
function grow(el) {
  el.style.height = 'auto';
  const max = window.innerHeight * 0.4;
  el.style.height = Math.min(el.scrollHeight, max) + 'px';
  el.style.overflowY = el.scrollHeight > max ? 'auto' : 'hidden';
}
function onEnter(el, fn) {
  el.addEventListener('input', () => grow(el));
  el.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); fn(e); } });
}
async function guard(fn) { try { await fn(); } catch (err) { alert(err.message); } }

/* Files dropped (the thread's composer, the quick bar): a folder is read through its entries, every file in it with
   its path in `rel` (`docs/notes/a.md`), less what is never worth sending (.git, node_modules…), DROP_MAX at most.
   Its entries must be taken before the first await: the browser empties the drop's data once the handler returns. */
const DROP_SKIP = /(^|\/)(\.git|node_modules|\.DS_Store|__pycache__|\.venv)(\/|$)/;
const DROP_MAX = 40;
async function dropWalk(entry, base, out) {
  if (out.length > DROP_MAX) return;   /* one more than the most, so the caller can say some were left */
  if (entry.isFile) { out.push(Object.assign(await new Promise((ok, no) => entry.file(ok, no)), { rel: base + entry.name })); return; }
  const rd = entry.createReader();
  for (;;) {
    const got = await new Promise((ok, no) => rd.readEntries(ok, no));   /* a batch at a time, until an empty one */
    if (!got.length) return;
    for (const e of got) { if (out.length > DROP_MAX) return; if (!DROP_SKIP.test(e.name)) await dropWalk(e, base + entry.name + '/', out); }
  }
}
function dropFiles(dt) {
  const entries = [...(dt.items || [])].map((i) => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
  const files = [...(dt.files || [])];
  if (!entries.length || entries.every((e) => e.isFile)) return Promise.resolve(files);
  return (async () => { const out = []; for (const e of entries) { if (!DROP_SKIP.test(e.name)) await dropWalk(e, '', out); } return out; })();
}
/* The name a file is uploaded under: a folder's file by its path (docs_notes_a.md), a pasted picture by the time. */
function dropName(file) {
  const rel = file.rel || file.webkitRelativePath || '';
  if (rel.includes('/')) return rel.replace(/\//g, '_');
  if (file.name && !/^image\.\w+$/.test(file.name)) return file.name;
  const stamp = new Date().toTimeString().slice(0, 8).replace(/:/g, '');
  return `pasted-${stamp}.${(file.type.split('/')[1] || 'bin').replace('jpeg', 'jpg')}`;
}

/* ---------------------------------------------------------------- chrome */
const ICON = {
  admin: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M4 7h9M19 7h1M4 12h3M13 12h7M4 17h10M20 17h0"/><circle cx="16" cy="7" r="2.2"/><circle cx="10" cy="12" r="2.2"/><circle cx="17" cy="17" r="2.2"/></svg>',
  rail: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="4.5" width="17" height="15" rx="3"/><line x1="9.5" y1="4.5" x2="9.5" y2="19.5"/></svg>',
  branch: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="7" r="2"/><path d="M6 7v10M18 9c0 5-12 3-12 8"/></svg>',
  github: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 16 16" fill="currentColor"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8z"/></svg>',
  remote: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M10 14a4 4 0 0 0 5.66 0l3-3a4 4 0 0 0-5.66-5.66l-1 1M14 10a4 4 0 0 0-5.66 0l-3 3a4 4 0 0 0 5.66 5.66l1-1"/></svg>',
  sun: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2.5V5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3 7 7M17 17l1.7 1.7M5.3 18.7 7 17M17 7l1.7-1.7"/></svg>',
  moon: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>',
  warn: '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" class="warnicon"><path d="M12 3.5 2.8 19.5h18.4z"/><path d="M12 10v4.2M12 17.2v.1"/></svg>',
  file: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><path d="M6 2.5h8l4.5 4.5v14.5H6z"/><path d="M14 2.5V7h4.5"/></svg>',
  msgs: '<svg aria-hidden="true" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M4 5h16v11H9l-5 4z"/></svg>',
  proj: '<svg aria-hidden="true" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M14 4.5v15"/></svg>',
  plan: '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="m3.5 6 1.5 1.5 3-3M3.5 12.5l1.5 1.5 3-3M4 19h3"/><path d="M11 6h9.5M11 12.5h9.5M11 19h9.5"/></svg>',
  split: '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="8" r="2"/><path d="M6 7v10M18 10c0 4-4 4-10.5 7.5"/></svg>',
  archive: '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="4.5" rx="1"/><path d="M5 8.5V19a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8.5M10 12.5h4"/></svg>',
  expand: '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M7 9l5-5 5 5M7 15l5 5 5-5"/></svg>',
  collapse: '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M7 4l5 5 5-5M7 20l5-5 5 5"/></svg>',
  reply: '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M10 5l-6 6 6 6"/><path d="M4 11h10a6 6 0 0 1 6 6v2"/></svg>',
  replyall: '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M8 5l-6 6 6 6"/><path d="M13 5l-6 6 6 6"/><path d="M7 11h8a6 6 0 0 1 6 6v2"/></svg>',
  fwd: '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M14 5l6 6-6 6"/><path d="M20 11H10a6 6 0 0 0-6 6v2"/></svg>',
  home: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z"/></svg>',
  list: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M9 6.5h11M9 12h11M9 17.5h11"/><circle cx="4.5" cy="6.5" r=".6" fill="currentColor"/><circle cx="4.5" cy="12" r=".6" fill="currentColor"/><circle cx="4.5" cy="17.5" r=".6" fill="currentColor"/></svg>',
  filter: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5h16l-6 7.5V19l-4-2v-4.5z"/></svg>',
  sort: '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M7 4v16M3.5 16.5 7 20l3.5-3.5M17 20V4M13.5 7.5 17 4l3.5 3.5"/></svg>',
  back: '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M19 12H5M11 6l-6 6 6 6"/></svg>',
  /* what a thread needs of the owner (swim/blocks.py WHY, whyIcon in inbox.js) */
  why_reply: '<svg aria-hidden="true" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 5v7a2 2 0 0 1-2 2H5M9 9l-4 5 4 5"/></svg>',
  why_blocked: '<svg aria-hidden="true" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.5"/><path d="M6 6l12 12"/></svg>',
  why_lock: '<svg aria-hidden="true" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="11" width="14" height="9.5" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>',
  why_waiting: '<svg aria-hidden="true" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M7 3.5h10M7 20.5h10M8 3.5c0 5 8 5 8 8.5s-8 3.5-8 8.5M16 3.5c0 5-8 5-8 8.5s8 3.5 8 8.5"/></svg>',
  why_stalled: '<svg aria-hidden="true" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.5"/><path d="M10 9v6M14 9v6"/></svg>',
  why_error: '<svg aria-hidden="true" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.5 2.8 19.5h18.4z"/><path d="M12 10v4.2M12 17.2v.1"/></svg>',
  /* launch: what starts a thread, in the small form of its button */
  rocket: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 4.5c2.5-1.3 4.6-1.5 5-1 .5.4.3 2.5-1 5L13 14l-3-3z"/><path d="M10 11 6.5 10.5 4 13l4 .5M13 14l.5 3.5L11 20l-.5-4"/><circle cx="15.8" cy="8.2" r="1.2"/><path d="M6.5 15.5c-1.3.4-2 1.8-2 4 2.2 0 3.6-.7 4-2"/></svg>',
  trash: '<svg aria-hidden="true" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13M10 11v5.5M14 11v5.5"/></svg>',
  chev: '<svg aria-hidden="true" width="9" height="9" viewBox="0 0 10 10"><path d="M2 6.5 5 3.5l3 3" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>',
};
/* A small ring chart: how much of something is used. */
function ring(frac, size, warn) {
  const h = size / 2, r = h - 1.5, c = 2 * Math.PI * r, f = Math.max(0, Math.min(1, frac || 0));
  return `<svg aria-hidden="true" class="ring ${warn ? 'warn' : ''}" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}"><circle class="track" cx="${h}" cy="${h}" r="${r}"/>${f ? `<circle class="used" cx="${h}" cy="${h}" r="${r}" stroke-dasharray="${(c * f).toFixed(2)} ${c.toFixed(2)}" transform="rotate(-90 ${h} ${h})"/>` : ''}</svg>`;
}
/* How much of the subscription's allowance has been used, as Claude Code last reported it.
   The ring shows the window closest to its limit. Hovering it, or focusing it, opens a card that
   says what it is and shows every window with when it resets. */
const WINDOW = { five_hour: '5-hour session', seven_day: 'Week', seven_day_opus: 'Week, Opus', seven_day_sonnet: 'Week, Sonnet' };
function resetIn(sec) {
  if (!sec) return '';
  const min = Math.round((sec * 1000 - Date.now()) / 60000);
  if (min <= 0) return 'resets now';
  if (min < 60) return `resets in ${min} min`;
  if (min < 24 * 60) return `resets in ${Math.floor(min / 60)} h${min % 60 ? ' ' + (min % 60) + ' min' : ''}`;
  return `resets ${when(new Date(sec * 1000).toISOString(), true)}`;
}
function usageChip() {
  const u = S.usage, rows = Object.entries((u && u.windows) || {}).filter(([, v]) => typeof v.used === 'number');
  if (!rows.length) return '';
  const [k, top] = rows.reduce((a, b) => (b[1].used > a[1].used ? b : a));
  const pct = Math.round(top.used * 100), limited = u.status === 'rejected', warn = top.used >= 0.8 || (u.status && u.status !== 'allowed');
  const state = limited ? 'Limit reached: agents wait until it resets.' : warn ? 'Close to the limit: agents may slow down or stop until it resets.' : '';
  const card = `<div class="usagecard" id="usagecard" role="tooltip">
    <div class="on">${esc(u.runtime)} usage</div>
    <p>How much of your Claude subscription's allowance has been used. Agents stop when a window is full, until it resets. The ring shows the window closest to its limit, now the ${esc((WINDOW[k] || k).toLowerCase())}.</p>
    ${rows.map(([n, v]) => { const p = Math.round(v.used * 100); return `<div class="win ${v.used >= 0.8 ? 'warn' : ''}">
      <div class="top"><span>${esc(WINDOW[n] || n)}</span><span class="num">${p}%</span></div>
      <div class="bar"><div style="width:${Math.min(100, p)}%"></div></div><small>${esc(resetIn(v.resets))}</small></div>`; }).join('')}
    ${state ? `<p class="state">${esc(state)}</p>` : ''}
    <p class="mu">Counts everything on this Claude account, not only Swim. Claude Code reports it while an agent works: last report ${esc(when(u.seen, true))}.</p></div>`;
  return `<span class="usage ${warn ? 'warn' : ''}" tabindex="0" role="img" aria-describedby="usagecard" aria-label="${esc(`${u.runtime} usage: ${pct}% of the ${(WINDOW[k] || k).toLowerCase()} allowance used`)}">${ring(top.used, 34, warn)}<span class="num">${pct}<small>%</small></span></span>${card}`;
}
/* The branch the workspace folder is on, what it has to push (↑) and pull (↓), and its remote's page when it has one.
   Clicking the branch opens a menu: Pull and Push, then the folder's other branches to switch to (threads' branches
   are left out). When one of them fails, the chip is marked and the menu says why, with a button that starts a
   thread holding all a fix needs. */
const BR = { menu: false, list: null, busy: '', fail: null };
function gitChip(w) {
  const g = w && w.git;
  if (!g) return '';
  const gh = g.host === 'github.com';
  const act = (op, label, n) => `<button type="button" class="act" data-sync="${op}" ${BR.busy ? 'disabled' : ''}>${BR.busy === op ? `${label}ing…` : label}${n ? ` <b>${op === 'push' ? '↑' : '↓'}${n}</b>` : ''}</button>`;
  const fail = BR.fail ? `<div class="fail" role="alert"><small>${esc(BR.fail.error)}</small>
    <button type="button" class="pill" data-gitfix>Fix it in a thread</button></div>` : '';
  const menu = BR.menu ? `<div class="menu" role="menu" aria-label="Branch">${fail}
    ${g.remote ? `<div class="acts">${act('pull', 'Pull', g.behind)}${act('push', 'Push', g.ahead)}</div>` : ''}
    ${BR.list === null ? '<small>Loading…</small>'
    : BR.list.map((b) => `<button type="button" role="menuitemradio" aria-checked="${b === g.branch}" data-branch="${esc(b)}">${esc(b)}</button>`).join('')
      || '<small>No other branch</small>'}</div>` : '';
  const n = (k, word) => g[k] ? `${g[k]} commit${g[k] > 1 ? 's' : ''} to ${word}` : '';
  const todo = [n('ahead', 'push'), n('behind', 'pull')].filter(Boolean).join(', ');
  const sync = `${g.ahead ? `<b class="ahead">↑${g.ahead}</b>` : ''}${g.behind ? `<b class="behind">↓${g.behind}</b>` : ''}`;
  const tip = BR.fail ? `${BR.fail.op} failed: click to see why` : `The workspace folder is on ${g.branch}${todo ? ` (${todo})` : ''}. Click to pull, push or switch`;
  return `${g.branch ? `<span class="branchwrap"><button type="button" class="branch ${BR.fail ? 'warn' : ''}" aria-haspopup="menu" aria-expanded="${BR.menu}" title="${esc(tip)}">${BR.fail ? ICON.warn : ICON.branch}<span>${esc(g.branch)}</span>${sync}</button>${menu}</span>` : ''}${g.remote
    ? `<a class="icon remote" href="${esc(g.remote)}" target="_blank" rel="noopener" aria-label="Open ${esc(g.remote)}" title="${esc(g.remote)}">${gh ? ICON.github : ICON.remote}</a>` : ''}`;
}
/* Run one git action from the menu; a failure is kept to show, with the way to have it fixed. */
async function gitDo(op, call) {
  const w = ws();
  BR.busy = op; BR.fail = null; gitBar();
  try { w.git = (await call()).git; }
  catch (err) { BR.fail = { op, error: err.message, branch: w.git.branch, wid: w.id, folder: w.path, remote: w.git.remote }; BR.menu = true; }
  finally { BR.busy = ''; gitBar(); }
}
function gitBar() {
  const box = $('#git');
  if (!box) return;
  const html = gitChip(ws());
  if (box.dataset.html === html) return;
  box.innerHTML = html; box.dataset.html = html;
  const b = $('#git .branch');
  if (b) b.onclick = () => guard(async () => {
    BR.menu = !BR.menu; BR.list = null; gitBar();
    if (!BR.menu) return;
    BR.list = (await api(`/ws/${S.route.wid}/branches`)).branches; gitBar();
    $('#git .menu button[aria-checked="true"]')?.focus();
  });
  box.querySelectorAll('[data-sync]').forEach((x) => { x.onclick = () => gitDo(x.dataset.sync,
    () => api(`/ws/${S.route.wid}/branch/${x.dataset.sync}`, 'POST')); });
  box.querySelectorAll('[data-branch]').forEach((x) => { x.onclick = () => {
    if (x.dataset.branch === ws().git.branch) { BR.menu = false; return gitBar(); }
    const name = x.dataset.branch;
    gitDo(`switch to ${name}`, () => api(`/ws/${S.route.wid}/branch`, 'POST', { text: name })).then(() => { if (!BR.fail) { BR.menu = false; gitBar(); } });
  }; });
  const fix = $('#git [data-gitfix]');
  if (fix) fix.onclick = () => guard(async () => {
    const f = BR.fail;
    const text = `In the workspace folder, git ${f.op} failed from the branch menu in the top bar.

- Folder: ${f.folder}
- Branch: ${f.branch}${f.remote ? `\n- Remote: ${f.remote}` : ''}
- What git said:
\`\`\`
${f.error}
\`\`\`

Find out why (\`git status\`, \`git log\` and the remote, run in that folder) and tell me what you found. For this you may run git in the workspace folder itself, not only in your worktree. Before anything that changes the folder or leaves this computer (a merge, a rebase, a reset, a push), stop and ask me with a confirm block.`;
    const t = await api(`/ws/${f.wid}/threads`, 'POST', { text });
    BR.fail = null; BR.menu = false; gitBar();
    go(`#/w/${f.wid}/t/${t.id}`);
  });
}
document.addEventListener('click', (e) => { if (BR.menu && !e.composedPath().includes($('#git'))) { BR.menu = false; gitBar(); } });
document.addEventListener('keydown', (e) => { if (BR.menu && e.key === 'Escape') { BR.menu = false; gitBar(); $('#git .branch')?.focus(); } });
/* [route, label, cmd+shift key]. Browsers keep cmd+shift+n/t/w/q/r and devtools keep i/j/c, so those are not used. */
const TABS = [['', 'Inbox', 'x'], ['people', 'People', 'p'], ['knowledge', 'Knowledge', 'k']];   /* Principles and Agents are tabs of Preferences (prefs.js) */
/* A panel a workspace switched on in its Preferences gets a tab after Inbox. */
const PANELS = { tasks: ['tasks', 'Backlog', 'b'], books: ['books', 'Administration', 'd'], calendar: ['calendar', 'Calendar', 'l'] };
/* A part a workspace switched off in its Preferences (`off`, store.PARTS: knowledge, agents, principles) loses its tab (Knowledge's on the bar, the
   others' in Preferences). Zero keeps them all. */
const partOn = (w, part) => !w || w.id === 'zero' || !(w.off || []).includes(part);
const tabs = () => { const w = seated(), on = ((w || {}).panels || []).map((p) => PANELS[p]).filter(Boolean); return [TABS[0], ...on, ...TABS.slice(1).filter(([id]) => partOn(w, id))]; };

function chrome() {
  const admin = S.route.page === 'admin', w = seated();
  applyTheme(admin || !w ? null : w.colour);
  const tab = ['inbox', 'thread', 'new', 'mail'].includes(S.route.page) ? '' : S.route.page;
  $('#bar').innerHTML = `
    <div class="left">
      ${Life.logo()}
      ${admin ? '' : `<div class="name">${w.under ? projectCrumb(w) : `<span class="num">${esc(w.num)}</span>`}<b>${esc(w.name)}</b></div>`}
      ${admin ? '' : `<div class="tabs">${tabs().map(([id, label, k]) => `<button class="${tab === id ? 'on' : ''}" data-go="${home()}${id ? '/' + id : ''}" data-layer="cmd" data-key="${k}">${label}</button>`).join('')}</div>`}
    </div>
    <div class="right">
      ${admin ? '' : '<span id="git"></span>'}
      <span id="usage" data-html="${esc(usageChip())}">${usageChip()}</span>
      <button class="icon" id="mode" aria-label="Switch to ${S.dark ? 'light' : 'dark'} mode" data-layer="cmd" data-key="m" data-label="${S.dark ? 'Light' : 'Dark'} mode">${S.dark ? ICON.sun : ICON.moon}</button>
      ${admin ? '' : `<button class="${S.route.page === 'wsadmin' ? 'on' : ''}" data-go="${home()}/admin" data-layer="cmd" data-key="a" data-label="Preferences">${w.id === 'zero' ? 'Settings' : 'Preferences'}</button>`}
    </div>`;
  const keep = $('#rail .list') ? $('#rail .list').scrollTop : 0;   /* the rail is redrawn often: keep where it was scrolled */
  /* The rail is always collapsed to the workspace numbers; hovering it shows their names. A workspace held on a
     permission shows a toad, even the one on screen, and its number blinks fast every 30 seconds: the delay follows
     the clock, so redrawing the rail does not restart the blink. */
  const settings = seatId() === 'zero' && S.route.page === 'wsadmin';   /* Settings is Zero's Preferences */
  const blink = `animation-delay:-${Date.now() % 30000}ms`;
  S.drawn = JSON.stringify(S.workspaces);
  $('#rail').innerHTML = `
    <div class="list">${S.workspaces.filter((x) => !x.under).map((x0) => {
      const x = railEntry(x0);   /* Zero's number also says what its projects hold (projects.js) */
      const cur = !admin && (x.id === seatId() || x.id === w.under);   /* in a project: its workspace's number is lit */
      const chip = cur ? `background:${pureOf(x.colour)};color:${onPureOf(x.colour)}` : `color:${accent(x.colour)}`;
      /* Top left, the state of its threads; top right, how many are in focus (focus.py), in bold, or else how many
         threads and mail conversations are unread, light. */
      const unread = x.unread + (x.unread_mail || 0);
      const flag = [x.asking ? 'waiting for permission' : x.working ? 'working' : '', x.focus ? `${x.focus} in focus` : unread ? `${unread} unread` : ''].filter(Boolean).join(', ');
      const count = x.focus ? `<span class="cnt focus">${x.focus}</span>` : unread ? `<span class="cnt">${unread}</span>` : '';
      /* option+digit picks workspaces 00 to 09: the hint brackets the last digit, 0[1]. */
      const key = /^0\d$/.test(x.num) ? `data-layer="opt" data-key="${x.num[1]}" data-at="1" data-label="${esc(x.num + ' ' + x.name)}"` : '';
      return `<button class="ws ${cur ? 'on' : ''}" aria-pressed="${cur}" aria-label="${esc(x.num + ' ' + x.name + (flag ? ', ' + flag : ''))}" data-go="#/w/${x.id}" ${key}>
        <span class="chip num" style="${chip}">${x.asking ? `<span class="blink" style="${blink}">${esc(x.num)}</span>` : esc(x.num)}${x.asking ? Life.icon('asking', { size: 9 }) : cur ? '' : x.working ? Life.icon('working', { size: 9 }) : ''}${count}</span><span class="label">${esc(x.name)}</span></button>`;
    }).join('')}</div>
    ${typeof muteRail === 'function' ? muteRail() : ''}
    <button class="ws global ${settings ? 'on' : ''}" aria-pressed="${settings}" aria-label="Settings" data-go="#/w/zero/admin" data-layer="cmd" data-key="u" data-label="Settings">
      <span class="chip">${ICON.admin}</span><span class="label">Settings</span></button>`;
  const list = $('#rail .list'), edges = () => {
    list.classList.toggle('more-up', list.scrollTop > 1);
    list.classList.toggle('more-down', list.scrollTop + list.clientHeight < list.scrollHeight - 1);
  };
  gitBar();
  list.scrollTop = keep; edges();
  if (typeof captureDraw === 'function') captureDraw();   /* the microphone or the camera in use: a red dot (capture.js) */
  list.onscroll = edges;
  $('#mode').onclick = () => { S.dark = !S.dark; localStorage.setItem('mode', S.dark ? 'dark' : 'light'); chrome(); };
  document.title = admin ? 'Swim' : `${w.name} · Swim`;
}
document.addEventListener('click', (e) => { const b = e.target.closest('[data-go]'); if (b) go(b.dataset.go); });
