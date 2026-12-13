/* Shared by the four explorer mockups: Swim's theme (as core.js makes it), sample sources, icons, formats, previews. */
const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

/* ------------------------------------------------------------ theme, as swim/web/core.js */
const S = { dark: matchMedia('(prefers-color-scheme: dark)').matches, colour: '#4F772D', narrow: false };
const h2r = (hex) => { const n = parseInt(hex.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
const css = (c) => `rgb(${c.map(Math.round).join(', ')})`;
const WHITE = [255, 255, 255], BLACK = [0, 0, 0];
function lum(c) { const ch = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2]); }
function hueOf(c) { const r = c[0] / 255, g = c[1] / 255, b = c[2] / 255, mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn; if (!d) return 0; const h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; return (h * 60 + 360) % 360; }
function hsl2rgb(h, s, l) { const a = s * Math.min(l, 1 - l); const f = (n) => { const k = (n + h / 30) % 12; return (l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1))) * 255; }; return [f(0), f(8), f(4)]; }
function accents(colour) {
  if (!colour) return { light: '#111111', dark: '#F2F2F2', pure: null, on: null };
  const A = h2r(colour); let t = 0, lt = A, dk = A;
  while (lum(lt) > 0.15 && t < 1) { t += 0.05; lt = mix(A, BLACK, t); }
  t = 0; while (lum(dk) < 0.3 && t < 1) { t += 0.05; dk = mix(A, WHITE, t); }
  return { light: css(lt), dark: css(dk), pure: colour, on: lum(A) > 0.18 ? css(mix(A, BLACK, 0.86)) : '#FFFFFF' };
}
function themeOf(colour) {
  const A = colour ? h2r(colour) : [138, 138, 138], B = colour ? hsl2rgb((hueOf(A) + 172) % 360, 0.53, 0.17) : [43, 43, 43];
  const ramp = (t) => mix(A, B, t); let T;
  if (S.dark) { const bg = mix(B, BLACK, 0.5); T = { bg, frame: mix(bg, ramp(0.55), 0.6), fg: mix(A, WHITE, 0.84), soft: mix(A, WHITE, 0.68), mu: mix(mix(A, WHITE, 0.55), ramp(0.6), 0.3), line: mix(bg, ramp(0.6), 0.35), tint: mix(bg, A, 0.24), faint: mix(ramp(0.5), WHITE, 0.12) }; }
  else { const bg = mix(mix(WHITE, A, 0.045), B, 0.02); T = { bg, frame: mix(WHITE, ramp(0.45), 0.42), fg: mix(B, BLACK, 0.3), soft: mix(B, WHITE, 0.12), mu: mix(B, WHITE, 0.3), line: mix(WHITE, ramp(0.5), 0.2), tint: mix(WHITE, A, 0.15), faint: mix(WHITE, ramp(0.5), 0.5) }; }
  const v = {}; for (const k in T) v['--' + k] = css(T[k]);
  const a = accents(colour);
  return { ...v, '--ac': a[S.dark ? 'dark' : 'light'], '--fill': a.pure || (S.dark ? '#F2F2F2' : '#111111'), '--onfill': a.on || (S.dark ? '#111111' : '#FFFFFF') };
}
function applyTheme() { const v = themeOf(S.colour); for (const k in v) document.documentElement.style.setProperty(k, v[k]); document.documentElement.style.colorScheme = S.dark ? 'dark' : 'light'; }

/* ------------------------------------------------------------ sample sources */
const NOW = new Date('2026-12-12T10:00:00');
const ago = (days, h = 9, m = 12) => { const d = new Date(NOW); d.setDate(d.getDate() - days); d.setHours(h, m); return d; };
const F = (name, size, days, extra = {}) => ({ name, size, mod: ago(days, 8 + (size % 11), size % 60), ...extra });
const D = (name, children, days = 3) => ({ name, dir: true, children, mod: ago(days, 16, 40) });

const SOURCES = [
  { id: 'local', name: 'This computer', where: '~/code/swim', kind: 'local', wait: 0,
    root: D('swim', [
      D('design', [F('Main.dc.html', 412800, 4), F('Palettes.dc.html', 88120, 20), F('README.md', 1840, 20), D('logo', [F('swim.svg', 2210, 31), F('swim-dark.svg', 2214, 31), F('icon.png', 48211, 31)], 31)], 4),
      D('docs', [F('CONCEPTS.md', 23110, 1), F('VISION.md', 9412, 6), F('VOICE.md', 7380, 4), F('CALENDAR.md', 5120, 12)], 1),
      D('swim', [F('store.py', 61240, 0), F('agent.py', 88410, 0), F('server.py', 14820, 2), D('web', [F('core.js', 41930, 0), F('app.js', 22140, 1), F('base.css', 9930, 1), F('index.html', 6120, 3)], 0)], 0),
      D('tests', [F('test_store.py', 31200, 0), F('test_agent.py', 27610, 1)], 0),
      D('Archive', [], 40),
      F('README.md', 12010, 2), F('pyproject.toml', 1320, 9), F('LICENSE', 11357, 60), F('screenshot-home.png', 612040, 5), F('demo.mp4', 18420311, 5),
    ], 0) },
  { id: 'remote', name: 'Server', where: 'swim-box:/srv', kind: 'remote', wait: 750,
    root: D('srv', [
      D('backups', [F('swim-2026-12-11.tar.gz', 210440120, 1), F('swim-2026-12-10.tar.gz', 209118020, 2), F('swim-2026-12-09.tar.gz', 208004410, 3)], 1),
      D('logs', [F('server.log', 3204110, 0), F('memory.json', 812, 0)], 0),
      D('swim-builds', [], 6),
      D('uploads', [F('scan-receipt.pdf', 381220, 2), F('whiteboard.jpg', 2104410, 3)], 2),
      F('docker-compose.yml', 1902, 14), F('.env', 412, 14), F('README.md', 2830, 14),
    ], 0) },
  { id: 'drive', name: 'Google Drive', where: 'Work account', kind: 'drive', wait: 1000,
    root: D('My Drive', [
      D('Clients', [D('Proposals', [F('Proposal v3.gdoc', 0, 1), F('Pricing.gsheet', 0, 2)], 1), D('Contracts', [F('Signed contract.pdf', 1402210, 9)], 9)], 1),
      D('Photos', [F('Offsite 01.jpg', 3120400, 15), F('Offsite 02.jpg', 2980110, 15), F('Offsite 03.jpg', 3310320, 15), F('Offsite 04.jpg', 2770140, 15), F('Team.png', 1840220, 15), F('Whiteboard.jpg', 2210380, 7)], 7),
      D('Finance', [F('Budget 2027.gsheet', 0, 3), D('Invoices', [F('INV-0042.pdf', 92110, 11), F('INV-0043.pdf', 94320, 4)], 4)], 3),
      D('Shared with me', [], 30),
      F('Roadmap.gdoc', 0, 0), F('Pitch deck.gslides', 0, 5), F('Logo.png', 88410, 22), F('Call notes.gdoc', 0, 1), F('Product tour.mp4', 41200400, 8),
    ], 0) },
];
const src = (id) => SOURCES.find((s) => s.id === id);
const nodeAt = (s, path) => path.reduce((n, name) => (n && n.dir ? n.children.find((c) => c.name === name) : null), src(s).root);
const sorted = (kids) => [...kids].sort((a, b) => (b.dir - a.dir) || a.name.localeCompare(b.name, undefined, { numeric: true }));

/* A folder of a remote source is fetched the first time it is opened: that is the loading state. Reload forgets it. */
const LOADED = new Set(['local:']);
const isLoaded = (s, path) => src(s).wait === 0 || LOADED.has(s + ':' + path.join('/'));
function list(s, path) {
  const key = s + ':' + path.join('/'), n = nodeAt(s, path);
  const done = () => sorted(n ? n.children : []);
  if (isLoaded(s, path)) return Promise.resolve(done());
  return new Promise((ok) => setTimeout(() => { LOADED.add(key); ok(done()); }, src(s).wait));
}
function forget(s) { for (const k of [...LOADED]) if (k.startsWith(s + ':')) LOADED.delete(k); }
/* Every file and folder of a source, with its path. */
function walk(s) {
  const out = [];
  const go = (n, path) => { for (const c of n.children) { const p = [...path, c.name]; out.push({ node: c, path: p }); if (c.dir) go(c, p); } };
  go(src(s).root, []);
  return out;
}

/* Fuzzy: the letters of the query in order; consecutive letters, word starts and the file's own name weigh more. */
function fuzzy(q, text) {
  q = q.toLowerCase(); const t = text.toLowerCase(); let i = 0, score = 0, last = -2; const idx = [];
  for (let j = 0; j < t.length && i < q.length; j++) {
    if (t[j] !== q[i]) continue;
    score += 1 + (j === last + 1 ? 3 : 0) + (j === 0 || /[\s/._-]/.test(t[j - 1]) ? 4 : 0);
    idx.push(j); last = j; i++;
  }
  if (i < q.length) return null;
  const base = t.lastIndexOf('/') + 1;
  score += idx.filter((j) => j >= base).length * 2 - t.length * 0.02;
  return { score, idx };
}
const marked = (text, idx = []) => { const set = new Set(idx); return [...text].map((c, i) => (set.has(i) ? `<mark>${esc(c)}</mark>` : esc(c))).join(''); };
function search(s, q, within = []) {
  const pre = within.join('/');
  return walk(s).filter((e) => !pre || e.path.join('/').startsWith(pre + '/'))
    .map((e) => { const full = e.path.join('/'); const m = fuzzy(q, full); return m && { ...e, full, ...m }; })
    .filter(Boolean).sort((a, b) => b.score - a.score).slice(0, 40);
}

/* ------------------------------------------------------------ kinds, formats */
const EXT = { md: 'md', py: 'code', js: 'code', css: 'code', html: 'code', yml: 'code', toml: 'code', json: 'json', png: 'image', jpg: 'image', svg: 'image',
  pdf: 'pdf', gdoc: 'doc', gsheet: 'sheet', csv: 'sheet', gslides: 'slides', mp4: 'video', gz: 'archive', zip: 'archive', log: 'text', env: 'text' };
const kindOf = (n) => (n.dir ? 'dir' : EXT[(n.name.split('.').pop() || '').toLowerCase()] || 'text');
const KIND_NAME = { dir: 'Folder', md: 'Markdown', code: 'Code', json: 'JSON', image: 'Image', pdf: 'PDF', doc: 'Google Doc', sheet: 'Spreadsheet', slides: 'Slides', video: 'Video', archive: 'Archive', text: 'Text' };
const extOf = (n) => { const e = n.name.includes('.') ? n.name.split('.').pop() : ''; return ({ gdoc: 'DOC', gsheet: 'SHEET', gslides: 'SLIDE', gz: 'TGZ' }[e] || e.toUpperCase()).slice(0, 4) || 'TXT'; };
function fmtSize(n) {
  if (n.dir) return `${n.children.length} item${n.children.length === 1 ? '' : 's'}`;
  if (!n.size) return '—';
  const u = ['B', 'KB', 'MB', 'GB']; let v = n.size, i = 0; while (v >= 1000 && i < 3) { v /= 1000; i++; }
  return `${v < 10 && i ? v.toFixed(1) : Math.round(v)} ${u[i]}`;
}
function fmtDate(d, short = false) {
  const days = Math.round((new Date(NOW).setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 864e5);
  const hm = d.toTimeString().slice(0, 5);
  if (days === 0) return short ? hm : `Today ${hm}`;
  if (days === 1) return short ? 'Yest.' : `Yesterday ${hm}`;
  if (days < 7) return d.toLocaleDateString('en', { weekday: short ? 'short' : 'long' });
  return d.toLocaleDateString('en', { month: 'short', day: 'numeric', ...(d.getFullYear() !== NOW.getFullYear() ? { year: 'numeric' } : {}) });
}

/* ------------------------------------------------------------ icons: monochrome, Swim's 1.6 stroke, the type written in */
const SV = (w, body, extra = '') => `<svg width="${w}" height="${w}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" ${extra}>${body}</svg>`;
function icon(n, w = 16) {
  const k = kindOf(n);
  if (k === 'dir') return `<span class="ic dir">${SV(w, '<path d="M3 7.5a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" fill="currentColor" fill-opacity=".16"/>')}</span>`;
  const glyph = { image: '<circle cx="10" cy="11" r="1.6"/><path d="M7 18l4-4 2 2 2-3 3 5"/>', video: '<path d="M10.5 10.5v6l5-3z" fill="currentColor" fill-opacity=".3"/>', sheet: '<path d="M7.5 11h9M7.5 14.5h9M12 11v7"/>', slides: '<rect x="7.5" y="10.5" width="9" height="6" rx="1"/>', archive: '<path d="M12 4v2M12 8v2M12 12v2"/><rect x="10.5" y="14" width="3" height="3" rx=".6"/>' }[k];
  const sheet = '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>';
  const label = glyph ? '' : `<text class="tag" x="12" y="17.2" text-anchor="middle" fill="currentColor" stroke="none">${esc(extOf(n).slice(0, 4))}</text>`;
  return `<span class="ic k-${k}">${SV(w, sheet + (glyph || '') + label)}</span>`;
}
const SRC_ICON = {
  local: SV(15, '<rect x="3.5" y="5" width="17" height="11" rx="2"/><path d="M2 19h20"/>'),
  remote: SV(15, '<rect x="4" y="4" width="16" height="7" rx="1.6"/><rect x="4" y="13" width="16" height="7" rx="1.6"/><path d="M8 7.5h.01M8 16.5h.01"/>'),
  drive: SV(15, '<path d="M8.5 4h7l6 10.5-3.5 6H6l-3.5-6z"/><path d="M8.5 4l6 10.5h7M2.5 14.5 6 20.5"/>'),
};
const UI = {
  search: SV(15, '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>'),
  chev: SV(12, '<path d="M9 6l6 6-6 6"/>'),
  down: SV(12, '<path d="M6 9l6 6 6-6"/>'),
  back: SV(15, '<path d="M15 6l-6 6 6 6"/>'),
  reload: SV(14, '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 5v6h-6"/>'),
  close: SV(15, '<path d="M6 6l12 12M18 6 6 18"/>'),
  tree: SV(15, '<rect x="3.5" y="4.5" width="17" height="15" rx="3"/><path d="M9.5 4.5v15"/>'),
  grid: SV(15, '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>'),
  emptyDir: SV(44, '<path d="M3 7.5a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" stroke-dasharray="2 2.2"/>', 'stroke-width="1"'),
  noMatch: SV(44, '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5M8.5 11h5"/>', 'stroke-width="1"'),
};
function sourceSwitch(cur, attr = 'data-src') {
  return `<div class="srcs" role="tablist" aria-label="Source">${SOURCES.map((s) => `<button role="tab" aria-selected="${s.id === cur}" class="${s.id === cur ? 'on' : ''}" ${attr}="${s.id}" title="${esc(s.name + ' · ' + s.where)}">${SRC_ICON[s.kind]}<span class="sl">${esc(s.name)}</span> <small>${esc(s.where)}</small></button>`).join('')}</div>`;
}
/* The breadcrumb: the source's root, then each folder. Past `keep` folders, the middle folds into "…". */
function crumbs(s, path, keep = 4) {
  const parts = [{ name: src(s).root.name, at: 0 }, ...path.map((p, i) => ({ name: p, at: i + 1 }))];
  const shown = parts.length > keep ? [parts[0], { gap: true }, ...parts.slice(-(keep - 1))] : parts;
  return `<nav class="crumbs" aria-label="Path">${shown.map((p, i) => (i ? '<span class="sep">' + UI.chev + '</span>' : '') + (p.gap ? '<span class="gap">…</span>'
    : `<button data-crumb="${p.at}" class="${p.at === path.length ? 'last' : ''}">${esc(p.name)}</button>`)).join('')}</nav>`;
}

/* ------------------------------------------------------------ previews */
let seedN = (s) => [...s].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);
/* A picture made from the name, so images have something to show without any outside file. */
function art(name, w = 320, h = 220) {
  const r = seedN(name), h1 = r % 360, h2 = (h1 + 40 + (r >> 8) % 80) % 360, sun = 30 + (r >> 4) % 60;
  const hill = (y, a) => `M0 ${y} Q ${w * 0.25} ${y - a} ${w * 0.5} ${y} T ${w} ${y} V ${h} H 0 Z`;
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="xMidYMid slice"><defs><linearGradient id="g${r}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="hsl(${h1} 55% 72%)"/><stop offset="1" stop-color="hsl(${h2} 50% 86%)"/></linearGradient></defs>
    <rect width="${w}" height="${h}" fill="url(#g${r})"/><circle cx="${w * sun / 100}" cy="${h * .34}" r="${h * .12}" fill="hsl(${h1 + 30} 80% 92%)"/>
    <path d="${hill(h * .68, h * .16)}" fill="hsl(${h2} 32% 46%)" opacity=".75"/><path d="${hill(h * .82, -h * .12)}" fill="hsl(${h1} 30% 30%)" opacity=".85"/></svg>`;
}
const SAMPLE = {
  md: (n) => `<div class="pvmd"><h3>${esc(n.name.replace(/\.md$/, ''))}</h3><p>A local app from which one person runs all their projects with agents. Each project is a workspace; each piece of work, a thread.</p><p>Threads have their own branch, merged when the work is done and checked.</p></div>`,
  code: (n) => `<pre class="pvtext">${esc(n.name.endsWith('.py') ? '"""' + n.name + ': workspaces and threads as plain files."""\nfrom pathlib import Path\nimport json\n\n\ndef read_json(path: Path):\n    """What a file held, kept until its stat changes."""\n    stat = path.stat()\n    key = (stat.st_mtime_ns, stat.st_size)\n    ...' : n.name.endsWith('.css') ? '.fx {\n  container-type: inline-size;\n  display: flex;\n  flex-direction: column;\n}\n.fx .row:hover { background: var(--tint); }' : n.name.endsWith('.yml') ? 'services:\n  swim:\n    image: swim:latest\n    restart: unless-stopped\n    ports: ["4747:4747"]\n    volumes:\n      - ./data:/data' : '/* ' + n.name + ' */\nconst $ = (s) => document.querySelector(s);\n\nfunction applyTheme(colour) {\n  const vars = themeOf(colour);\n  for (const k in vars) root.setProperty(k, vars[k]);\n}')}</pre>`,
  json: () => `<pre class="pvtext">{\n  "rss_mb": 812,\n  "limit_mb": 4096,\n  "killed": [],\n  "checked": "2026-12-12T09:58:00"\n}</pre>`,
  text: (n) => `<pre class="pvtext">${esc(n.name === '.env' ? 'SWIM_BIND=0.0.0.0\nSWIM_OWNERS=••••••••\nGEMINI_API_KEY=••••••••' : n.name.endsWith('.log') ? '09:58:02 GET /api/state 200 18ms\n09:58:04 Slow: GET /api/mail took 512 ms\n09:58:12 POST /api/ws/swim/threads 200\n09:59:40 pulse: 3 listeners' : 'MIT License\n\nPermission is hereby granted, free of charge, to any person obtaining a copy of this software…')}</pre>`,
  image: (n) => art(n.name),
  video: (n) => art(n.name) .replace('</svg>', `<circle cx="160" cy="110" r="26" fill="rgb(0 0 0 / .45)"/><path d="M152 97v26l22-13z" fill="#fff"/></svg>`),
  pdf: () => `<div class="pvpage"><i class="h"></i>${'<i></i>'.repeat(4)}<i style="width:70%"></i><br>${'<i></i>'.repeat(3)}<i style="width:40%"></i></div>`,
  doc: () => `<div class="pvpage"><i class="h"></i><i></i><i></i><i style="width:80%"></i><br><i></i><i style="width:60%"></i></div>`,
  sheet: () => `<table class="pvsheet"><tr><th></th><th>Q1</th><th>Q2</th><th>Q3</th></tr><tr><td>Hosting</td><td class="n">1 200</td><td class="n">1 260</td><td class="n">1 300</td></tr><tr><td>Tools</td><td class="n">640</td><td class="n">640</td><td class="n">700</td></tr><tr><td>Travel</td><td class="n">2 100</td><td class="n">300</td><td class="n">900</td></tr><tr><th>Total</th><td class="n">3 940</td><td class="n">2 200</td><td class="n">2 900</td></tr></table>`,
  slides: (n) => `<div style="padding:16px"><div style="aspect-ratio:16/9;border-radius:6px;background:var(--fill);color:var(--onfill);display:flex;flex-direction:column;justify-content:flex-end;padding:16px"><b style="font-size:16px;font-weight:600">${esc(n.name.replace(/\.\w+$/, ''))}</b><span style="font-size:11px;opacity:.8">12 slides</span></div></div>`,
  archive: () => `<pre class="pvtext">swim/.swim/threads/     2 140 files\nswim/.swim/knowledge/     318 files\nswim/.swim/records/     1 902 files</pre>`,
};
const VISUAL = new Set(['image', 'video']);
function previewBody(n) {
  const k = kindOf(n);
  if (k === 'dir') {
    const kinds = {}; for (const c of n.children) { const kk = kindOf(c); kinds[kk] = (kinds[kk] || 0) + 1; }
    return `<div class="pvbody"><div class="pvdir">${n.children.length ? Object.entries(kinds).map(([kk, c]) => `<div>${c} × ${KIND_NAME[kk]}</div>`).join('') : '<div class="mu">This folder is empty.</div>'}</div></div>`;
  }
  return `<div class="pvbody ${VISUAL.has(k) ? 'art' : ''}">${(SAMPLE[k] || SAMPLE.text)(n)}</div>`;
}
function preview(s, path, opt = {}) {
  const n = nodeAt(s, path), k = kindOf(n);
  const where = src(s).kind === 'drive' ? `${src(s).name} › ${path.join(' › ')}` : `${src(s).where.replace(/\/$/, '')}/${path.join('/')}`;
  return `<div class="pv">
    <div class="pvhead">${icon(n, 32)}<div><b title="${esc(n.name)}">${esc(n.name)}</b><div class="mu">${KIND_NAME[k]} · ${fmtSize(n)}</div></div></div>
    ${opt.noBody ? '' : previewBody(n)}
    <dl class="pvmeta"><dt>Modified</dt><dd>${fmtDate(n.mod)}</dd><dt>Where</dt><dd class="mono" style="font-size:11.5px">${esc(where)}</dd>${n.dir ? '' : `<dt>Kind</dt><dd>${KIND_NAME[k]}</dd>`}</dl>
    <div class="pvacts">${n.dir ? '<button class="main" data-act="open">Open</button>' : '<button class="main" data-act="project">Open in projector</button><button data-act="attach">Attach to thread</button>'}<button data-act="copy">Copy path</button></div>
  </div>`;
}
const loadingRows = (count = 7, cls = 'row') => Array.from({ length: count }, (_, i) => `<div class="${cls} skelrow" aria-hidden="true"><span class="skel" style="width:16px;height:16px;border-radius:4px"></span><span class="skel" style="width:${38 + (i * 37) % 45}%"></span></div>`).join('');
const emptyFolder = (where) => `<div class="empty"><span class="art">${UI.emptyDir}</span><b>Nothing here yet</b><span>${esc(where)} is empty. Drop files here, or ask the agent to put some.</span></div>`;
const noMatch = (q) => `<div class="empty"><span class="art">${UI.noMatch}</span><b>No match for “${esc(q)}”</b><span>Letters in order count: “stpy” finds store.py.</span><button data-act="clearq">Clear the search</button></div>`;

/* ------------------------------------------------------------ the mockup frame */
const COLOURS = [['#4F772D', 'Swim'], [null, 'Zero'], ['#2D5D77', 'Blue'], ['#A4471F', 'Rust']];
let toastT;
function toast(text) { let t = $('.toast'); if (!t) { t = document.createElement('div'); t.className = 'toast'; document.body.append(t); } t.textContent = text; t.classList.add('show'); clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove('show'), 1600); }
function frame(meta, draw) {
  const u = new URLSearchParams(location.search);   /* ?narrow&dark: open the mockup in that state */
  if (u.has('narrow')) S.narrow = true; if (u.has('dark')) S.dark = true; if (u.has('light')) S.dark = false;
  document.title = `Explorer ${meta.letter} · ${meta.name}`;
  document.body.innerHTML = `<div class="mock">
    <header class="mhead"><div>
      <h1><span class="num">${meta.letter}</span>${esc(meta.name)}</h1>
      <div class="why"><b>Best at:</b> ${meta.best} <b>Costs:</b> ${meta.cost}</div>
      <div class="try">${meta.tryit}</div></div>
      <div class="knobs">
        <div class="seg" id="kwidth"><button data-w="wide" class="on">Wide · Settings</button><button data-w="narrow">Narrow · Projector</button></div>
        <div class="seg" id="kmode"><button data-m="light">Light</button><button data-m="dark">Dark</button></div>
        <div class="dots" id="kcol">${COLOURS.map(([c, n]) => `<button title="${n} workspace" data-c="${c || ''}" style="background:${c || '#8a8a8a'}"></button>`).join('')}</div>
      </div></header>
    <div class="stagebox"><div class="stagelabel" id="slabel"></div><div class="stage" id="stage"><div class="fx" id="fx"></div></div></div></div>`;
  const sync = () => {
    applyTheme();
    $('#stage').classList.toggle('narrow', S.narrow);
    $('#slabel').textContent = S.narrow ? 'Projector side pane, 380 px wide' : 'Settings page, full width';
    $('#kwidth').querySelectorAll('button').forEach((b) => b.classList.toggle('on', (b.dataset.w === 'narrow') === S.narrow));
    $('#kmode').querySelectorAll('button').forEach((b) => b.classList.toggle('on', (b.dataset.m === 'dark') === S.dark));
    $('#kcol').querySelectorAll('button').forEach((b) => b.classList.toggle('on', (b.dataset.c || null) === S.colour));
  };
  $('#kwidth').onclick = (e) => { const b = e.target.closest('button'); if (!b) return; S.narrow = b.dataset.w === 'narrow'; sync(); draw(); };
  $('#kmode').onclick = (e) => { const b = e.target.closest('button'); if (!b) return; S.dark = b.dataset.m === 'dark'; sync(); };
  $('#kcol').onclick = (e) => { const b = e.target.closest('button'); if (!b) return; S.colour = b.dataset.c || null; sync(); };
  sync(); draw();
}
/* The preview's buttons, the same in every mockup. */
function actions(e, s, path, open) {
  const b = e.target.closest('[data-act]'); if (!b) return false;
  const where = `${src(s).where}/${path.join('/')}`;
  if (b.dataset.act === 'copy') toast('Copied ' + where);
  if (b.dataset.act === 'attach') toast(`${path[path.length - 1]} attached to the next message`);
  if (b.dataset.act === 'project') toast(`${path[path.length - 1]} opened in the projector`);
  if (b.dataset.act === 'open' && open) open();
  return true;
}
