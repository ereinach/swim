'use strict';
/* Figures: the drawings an agent puts in its reply, shown in the conversation, and enlarged in the projector.

   A fenced block whose name is one of FIGURES is drawn instead of shown as code (md in core.js asks
   `figure`). What follows the name on the fence line is its caption:

     ```svg The first architecture        one SVG drawing, as the agent wrote it
     ```mindmap What a thread holds      an indented list, its first line the centre, laid out here

   An SVG is cleaned before it is drawn (no scripts, no styles that would reach the page, no outside
   addresses) and its ids are made its own, so two figures never mix their markers. It is drawn in the
   page, so it takes the page's colours: `currentColor`, `var(--ac)`, `var(--tint)`… The Enlarge button
   sends the figure to the server, which keeps it as a projection of the thread (swim/projector.py
   `figure`), and opens it in the projector. To draw a new kind, add an entry to FIGURES: it turns
   the block's text into an SVG string, or null when it cannot. */
const FIG = { src: new Map() };   /* src: each figure drawn, by its key, with what the Enlarge button sends */
/* A figure's key comes from what it is made of: drawn again at a refresh, it is the same HTML, so the message holding it
   is not drawn again (piecesDraw), and what the owner is typing in a card below it keeps its focus. */
function figKey(...parts) {
  let h = 0x811c9dc5;
  for (const c of parts.join('\u0000')) h = Math.imul(h ^ c.codePointAt(0), 0x01000193);
  return (h >>> 0).toString(36);
}
const FIG_DROP = new Set(['script', 'style', 'foreignobject', 'iframe', 'object', 'embed', 'a', 'set', 'animate', 'animatemotion', 'animatetransform', 'handler', 'listener']);

/* An SVG, cleaned, as a string; null when it is not one. `prefix` makes its ids its own. */
function cleanSvg(src, prefix = '') {
  const doc = new DOMParser().parseFromString(String(src).trim(), 'image/svg+xml');
  const svg = doc.documentElement;
  if (!svg || svg.nodeName.toLowerCase() !== 'svg' || doc.querySelector('parsererror')) return null;
  const refs = (v) => prefix ? v.replace(/url\(\s*(['"]?)#/g, `url($1#${prefix}`) : v;
  for (const el of [svg, ...svg.querySelectorAll('*')]) {
    if (el !== svg && FIG_DROP.has(el.localName.toLowerCase())) { el.remove(); continue; }
    for (const a of [...el.attributes]) {
      const name = a.name.toLowerCase(), v = a.value.trim();
      if (name.startsWith('on')) el.removeAttribute(a.name);
      else if (name === 'href' || name === 'xlink:href') {
        if (v.startsWith('#')) el.setAttribute(a.name, '#' + prefix + v.slice(1));
        else if (!/^data:image\/(png|jpe?g|gif|webp);/i.test(v)) el.removeAttribute(a.name);   /* nothing is fetched from outside */
      }
      else if (name === 'id') el.setAttribute('id', prefix + v);
      else if (/url\(/i.test(v)) {
        if (/url\(\s*['"]?(?!#)/i.test(v)) el.removeAttribute(a.name);
        else el.setAttribute(a.name, refs(a.value));
      }
    }
  }
  /* In the conversation it is drawn at its own size, or smaller; enlarged, it takes the room it is given.
     So it needs both: a viewBox from its size, or a size from its viewBox. */
  const w = parseFloat(svg.getAttribute('width')), h = parseFloat(svg.getAttribute('height'));
  const vb = (svg.getAttribute('viewBox') || '').trim().split(/[\s,]+/).map(Number);
  if (vb.length !== 4 && w > 0 && h > 0) svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
  else if (vb.length === 4 && vb[2] > 0 && vb[3] > 0 && !(w > 0)) { svg.setAttribute('width', vb[2]); svg.setAttribute('height', vb[3]); }
  svg.setAttribute('role', 'img');
  return new XMLSerializer().serializeToString(svg);
}

/* A mind map from an indented list: the first line is the centre, each line under it a branch. */
let figCtx = null;
const textWidth = (s, font) => {
  figCtx = figCtx || document.createElement('canvas').getContext('2d');
  figCtx.font = font;
  return figCtx.measureText(s).width;
};
function mindmapTree(text) {
  const root = { text: '', kids: [], ind: -1 }, stack = [root];
  for (const raw of String(text).split('\n')) {
    if (!raw.trim()) continue;
    const lead = raw.match(/^\s*/)[0].replace(/\t/g, '  ').length, m = raw.trim().match(/^([-*+]|\d+[.)])\s+(.*)$/);
    const node = { text: (m ? m[2] : raw.trim()).replace(/\*\*/g, ''), kids: [], ind: lead + (m ? 1 : 0) };
    while (stack.length > 1 && stack[stack.length - 1].ind >= node.ind) stack.pop();
    stack[stack.length - 1].kids.push(node);
    stack.push(node);
  }
  return root.kids.length === 1 ? root.kids[0] : root.kids.length ? { text: '', kids: root.kids } : null;
}
function mindmap(text, title) {
  const top = mindmapTree(text);
  if (!top) return null;
  if (!top.text) top.text = title || 'Map';
  const H = 30, GAP = 10, COL = 44, PAD = 8;
  const font = (d) => `${d ? (d === 1 ? 500 : 400) : 600} ${d ? 13 : 14}px system-ui, -apple-system, sans-serif`;
  const widths = [];
  let y = 0;
  /* each leaf takes the next row; a branch sits in the middle of its own */
  const place = (n, d) => {
    n.d = d; n.w = Math.min(260, Math.ceil(textWidth(n.text, font(d))) + 24);
    widths[d] = Math.max(widths[d] || 0, n.w);
    if (!n.kids.length) { n.y = y; y += H + GAP; return; }
    n.kids.forEach((k) => place(k, d + 1));
    n.y = (n.kids[0].y + n.kids[n.kids.length - 1].y) / 2;
  };
  place(top, 0);
  const xs = widths.reduce((a, w, i) => [...a, i ? a[i - 1] + widths[i - 1] + COL : PAD], []);
  const W = xs[xs.length - 1] + widths[widths.length - 1] + PAD, Ht = y - GAP + 2 * PAD;
  const clip = (s, n) => { if (textWidth(s, font(n.d)) <= n.w - 24) return s; let t = s; while (t.length > 1 && textWidth(t + '…', font(n.d)) > n.w - 24) t = t.slice(0, -1); return t === s ? s : t + '…'; };
  const edges = [], nodes = [];
  const draw = (n) => {
    const x = xs[n.d], cy = n.y + PAD + H / 2;
    for (const k of n.kids) {
      const x1 = x + n.w, y1 = cy, x2 = xs[k.d], y2 = k.y + PAD + H / 2, mx = (x1 + x2) / 2;
      edges.push(`<path d="M${x1} ${y1}C${mx} ${y1} ${mx} ${y2} ${x2} ${y2}" fill="none" stroke="var(--ac, #888)" stroke-opacity=".55" stroke-width="1.5"/>`);
      draw(k);
    }
    const [fill, stroke, ink] = n.d === 0 ? ['var(--fill, #333)', 'none', 'var(--onfill, #fff)'] : n.d === 1 ? ['var(--tint, #eee)', 'var(--ac, #888)', 'currentColor'] : ['var(--bg, #fff)', 'var(--line, #ccc)', 'currentColor'];
    nodes.push(`<g><title>${esc(n.text)}</title><rect x="${x}" y="${n.y + PAD}" width="${n.w}" height="${H}" rx="${H / 2}" fill="${fill}" stroke="${stroke}"/>`
      + `<text x="${x + n.w / 2}" y="${cy}" text-anchor="middle" dominant-baseline="central" fill="${ink}" style="font:${font(n.d)}">${esc(clip(n.text, n))}</text></g>`);
  };
  draw(top);
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${Ht}" width="${W}" height="${Ht}">${edges.join('')}${nodes.join('')}</svg>`;
}

/* A chart from CSV: a `type:` line (bar, line, hbar), then a header row; the first column holds the labels, each
   other column a series. Each mark says its value on hover. */
const CHART_INK = ['var(--ac, #3b6fe0)', 'color-mix(in srgb, var(--ac, #3b6fe0) 40%, var(--mu, #888))', 'var(--mu, #888)',
  'color-mix(in srgb, var(--ac, #3b6fe0) 35%, var(--fg, #222))', 'color-mix(in srgb, var(--ac, #3b6fe0) 30%, var(--bg, #fff))'];
const chartNum = (v) => { const n = Number(String(v).replace(/[\s%$€£]/g, '').replace(/,(?=\d{1,2}$)/, '.').replace(/,/g, '')); return isFinite(n) ? n : null; };
const chartFmt = (n) => Math.abs(n) >= 1e6 ? +(n / 1e6).toFixed(1) + 'M' : Math.abs(n) >= 1e4 ? +(n / 1e3).toFixed(1) + 'k' : String(+n.toFixed(2));
function chart(text) {
  const lines = String(text).trim().split('\n');
  const kind = (/^\s*type\s*:\s*(\w+)/i.exec(lines[0]) || [])[1];
  if (kind) lines.shift();
  const rows = cells(lines.join('\n').trim(), lines.some((l) => l.includes('\t')) ? '\t' : ',').map((r) => r.map((c) => c.trim()));
  if (rows.length < 2 || rows[0].length < 2) return null;
  const series = rows[0].slice(1), data = rows.slice(1).map((r) => ({ label: r[0], v: series.map((_, k) => chartNum(r[k + 1])) }));
  const all = data.flatMap((d) => d.v).filter((v) => v !== null);
  if (!all.length) return null;
  const type = /^(line|hbar)$/i.test(kind || '') ? kind.toLowerCase() : 'bar';
  const font = '12px system-ui, -apple-system, sans-serif', ink = (k) => CHART_INK[k % CHART_INK.length];
  /* the scale, on round numbers, from zero */
  const lo = Math.min(0, ...all), hi = Math.max(0, ...all) || 1, raw = (hi - lo) / 4, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((x) => x * mag).find((x) => x >= raw), top = Math.ceil(hi / step) * step, bot = Math.floor(lo / step) * step;
  const ticks = []; for (let v = bot; v <= top + step / 2; v += step) ticks.push(+v.toFixed(10));
  const legend = series.length > 1 ? 24 : 0, hor = type === 'hbar';
  const labW = hor ? Math.min(180, Math.max(...data.map((d) => textWidth(d.label, font))) + 12) : Math.max(...ticks.map((v) => textWidth(chartFmt(v), font))) + 12;
  const W = 640, H = hor ? legend + 24 + data.length * Math.max(22, series.length * 14 + 10) : 320, L = labW, R = 16, T = 12 + legend, B = hor ? 24 : 36;
  const pw = W - L - R, ph = H - T - B, val = (v) => (v - bot) / (top - bot || 1);
  const out = [], esc2 = (x) => esc(String(x));
  if (legend) {
    let x = L;
    series.forEach((name, k) => { out.push(`<rect x="${x}" y="8" width="10" height="10" rx="2" style="fill:${ink(k)}"/><text x="${x + 15}" y="17" style="font:${font};fill:var(--mu, #888)">${esc2(name)}</text>`); x += 30 + textWidth(name, font); });
  }
  const band = (hor ? ph : pw) / data.length;
  for (const v of ticks) {   /* the grid, and the values along it */
    const p = val(v);
    out.push(hor ? `<line x1="${L + p * pw}" x2="${L + p * pw}" y1="${T}" y2="${T + ph}" style="stroke:var(--line, #ddd)"/><text x="${L + p * pw}" y="${H - 6}" text-anchor="middle" style="font:${font};fill:var(--mu, #888)">${chartFmt(v)}</text>`
      : `<line x1="${L}" x2="${L + pw}" y1="${T + ph - p * ph}" y2="${T + ph - p * ph}" style="stroke:var(--line, #ddd)"/><text x="${L - 8}" y="${T + ph - p * ph + 4}" text-anchor="end" style="font:${font};fill:var(--mu, #888)">${chartFmt(v)}</text>`);
  }
  const zero = val(0);
  data.forEach((d, i) => {
    const c = (i + 0.5) * band, lab = d.label.length > 14 && !hor && data.length > 6 ? d.label.slice(0, 12) + '…' : d.label;
    out.push(hor ? `<text x="${L - 8}" y="${T + c + 4}" text-anchor="end" style="font:${font};fill:currentColor">${esc2(d.label)}</text>`
      : `<text x="${L + c}" y="${T + ph + 20}" text-anchor="middle" style="font:${font};fill:currentColor">${esc2(lab)}</text>`);
    if (type === 'line') return;
    const g = band * 0.72, w = g / series.length;
    d.v.forEach((v, k) => {
      if (v === null) return;
      const a = Math.min(zero, val(v)), len = Math.abs(val(v) - zero), off = c - g / 2 + k * w, tip = `<title>${esc2(d.label)}${series.length > 1 ? ' · ' + esc2(series[k]) : ''}: ${esc2(v)}</title>`;
      out.push(hor ? `<rect x="${L + a * pw}" y="${T + off + 1}" width="${Math.max(1, len * pw)}" height="${Math.max(1, w - 2)}" rx="2" style="fill:${ink(k)}">${tip}</rect>`
        : `<rect x="${L + off + 1}" y="${T + ph - (a + len) * ph}" width="${Math.max(1, w - 2)}" height="${Math.max(1, len * ph)}" rx="2" style="fill:${ink(k)}">${tip}</rect>`);
    });
  });
  if (type === 'line') series.forEach((name, k) => {
    const pts = data.map((d, i) => d.v[k] === null ? null : [L + (i + 0.5) * band, T + ph - val(d.v[k]) * ph]);
    out.push(`<polyline points="${pts.filter(Boolean).map((p) => p.join(',')).join(' ')}" style="fill:none;stroke:${ink(k)};stroke-width:2;stroke-linejoin:round"/>`);
    pts.forEach((p, i) => { if (p) out.push(`<circle cx="${p[0]}" cy="${p[1]}" r="3.5" style="fill:${ink(k)}"><title>${esc2(data[i].label)}${series.length > 1 ? ' · ' + esc2(name) : ''}: ${esc2(data[i].v[k])}</title></circle>`); });
  });
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}">${out.join('')}</svg>`;
}

const FIGURES = {
  chart: (text) => chart(text),
  svg: (text) => cleanSvg(text),
  mindmap: (text, title) => mindmap(text, title),
};
const FIG_BIG = '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/></svg>';

/* The HTML of a figure, for md; null when the block cannot be drawn (it is then shown as code). */
function figure(kind, text, title) {
  if (!FIGURES[kind]) return null;
  let svg = null;
  try { svg = FIGURES[kind](text, title); } catch (err) { svg = null; }
  if (!svg) return null;
  const n = figKey(kind, text, title || ''), own = cleanSvg(svg, `f${n}-`);
  if (!own) return null;
  FIG.src.set(n, { svg, title: title || ({ mindmap: 'Mind map', chart: 'Chart' }[kind] || 'Figure') });
  if (FIG.src.size > 400) FIG.src.delete(FIG.src.keys().next().value);
  return `<figure class="fig" data-fig="${n}"><div class="figbox">${own}</div>${title ? `<figcaption>${esc(title)}</figcaption>` : ''}`
    + `<button type="button" class="figbig" aria-label="Enlarge, in the projector" title="Enlarge, in the projector">${FIG_BIG}</button></figure>`;
}

/* Enlarge: the figure becomes a projection of the thread on screen (once: the same drawing is the same projection). */
document.addEventListener('click', (e) => {
  const b = e.target.closest('.figbig');
  if (!b) return;
  const f = FIG.src.get(b.closest('.fig').dataset.fig), t = shownThread();
  if (!f || !t) return;
  guard(async () => {
    b.disabled = true;
    try {
      const p = await api(`/ws/${S.route.wid}/threads/${t.id}/figures`, 'POST', f);
      if (!(t.projections || []).some((x) => x.id === p.id)) t.projections = [...(t.projections || []), p];
      openProjection(p);
    } finally { b.disabled = false; }
  });
});
