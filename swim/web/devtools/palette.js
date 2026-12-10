/* Palette lab, a devtool: a floating panel to find how a workspace's palette should come from one colour.
   On top, the origin colours. Picking one paints Swim with the palette it makes and shows it as a horizontal swatch,
   a picker under each colour. Changing a colour shows at once in the swatch and in Swim. Under each colour, six lines:
   its value in HSL, HSV and HWB, then the same three as the difference from the origin colour. A colour box is dragged
   to put its column elsewhere; the name above it is written in place. At the bottom, the swatches saved: each can be
   renamed, its colours changed, used again (it paints Swim), updated from the swatch above, or deleted.
   On the right, a colour wheel in HSL, HSV or HWB with every colour of the swatch as a point: hue is the angle, the
   second channel the distance from the centre, the third stays as it is. Dragging the origin moves every point with it,
   keeping each one's difference from the origin; dragging any other point moves that point alone.

   Open and close it with Ctrl+Option+P. To remove it: delete swim/web/devtools/ and its <script> line in
   index.html. It reaches into core.js only through applyTheme, S, ws, chrome and hueOf. */
'use strict';
(() => {
  const KEY = 'palette-lab';
  const TOKENS = ['fill', 'onfill', 'ac', 'bg', 'frame', 'line', 'tint', 'fg', 'soft', 'mu', 'faint', 'adv', 'advsoft'];
  const saved = JSON.parse(localStorage.getItem(KEY) || 'null') || {};
  /* edits: { dark|light: { origin hex: { token: hex } } }, what was changed by hand, per origin colour */
  /* order: the columns as the owner arranged them; names: { token: the name the owner gave it } */
  const L = { open: !!saved.open, origin: saved.origin || '', edits: saved.edits || { dark: {}, light: {} }, x: saved.x ?? 24, y: saved.y ?? 80,
    order: [...(saved.order || []).filter((t) => TOKENS.includes(t)), ...TOKENS.filter((t) => !(saved.order || []).includes(t))], names: saved.names || {},
    /* swatches: [{ id, name, origin, mode, colours: { token: hex } }]; active: the id of the one in use */
    swatches: saved.swatches || [], active: saved.active || null,
    space: saved.space || 'HSL' };
  const keep = () => localStorage.setItem(KEY, JSON.stringify(L));
  const mode = () => (S.dark ? 'dark' : 'light');

  /* --------------------------------------------------------------------------- colour */
  const hex = (c) => '#' + c.map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')).join('').toUpperCase();
  const rgb = (h) => { const n = parseInt(h.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
  /* [h, s, l], [h, s, v], [h, w, b]: hue in degrees, the rest in percent */
  function spaces(c) {
    const [r, g, b] = c.map((v) => v / 255), mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn, l = (mx + mn) / 2, h = hueOf(c);
    return { HSL: [h, d === 0 ? 0 : (d / (1 - Math.abs(2 * l - 1))) * 100, l * 100], HSV: [h, mx === 0 ? 0 : (d / mx) * 100, mx * 100], HWB: [h, mn * 100, (1 - mx) * 100] };
  }
  const n = (v) => String(Math.round(v));
  const signed = (v) => { const x = Math.round(v); return x > 0 ? '+' + x : x < 0 ? '−' + -x : '0'; };
  const turn = (d) => ((d + 540) % 360) - 180;  /* a hue difference, from −180 to 180 */
  /* back from a space to rgb: [h, a, b] as spaces() gives them */
  function hsl2(h, s, l) { const a = s * Math.min(l, 1 - l), f = (k0) => { const k = (k0 + h / 30) % 12; return (l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1))) * 255; }; return [f(0), f(8), f(4)]; }
  const FROM = {
    HSL: (h, s, l) => hsl2(h, s / 100, l / 100),
    HSV: (h, s, v) => { s /= 100; v /= 100; const l = v * (1 - s / 2); return hsl2(h, l === 0 || l === 1 ? 0 : (v - l) / Math.min(l, 1 - l), l); },
    HWB: (h, w, b) => { w /= 100; b /= 100; if (w + b >= 1) { const g = (w / (w + b)) * 255; return [g, g, g]; } return hsl2(h, 1, 0.5).map((v) => v * (1 - w - b) + w * 255); },
  };
  const clamp = (v) => Math.max(0, Math.min(100, v));
  const lines = (c, origin) => {
    const a = spaces(c), o = spaces(origin);
    return [...['HSL', 'HSV', 'HWB'].map((k) => a[k].map(n).join(' ')),
      ...['HSL', 'HSV', 'HWB'].map((k) => [signed(turn(a[k][0] - o[k][0])), signed(a[k][1] - o[k][1]), signed(a[k][2] - o[k][2])].join(' '))];
  };

  /* ------------------------------------------------------------------- the hook into the app */
  const base = applyTheme;
  const wsColour = () => { const w = ws(); return (S.route.page !== 'admin' && w && w.colour) || null; };
  const origin = () => L.origin || wsColour() || '#8A8A8A';
  applyTheme = (colour) => {  // eslint-disable-line no-global-assign
    if (!L.open) return base(colour);
    base(L.origin || colour);
    const root = document.documentElement.style;
    for (const [t, c] of Object.entries(L.edits[mode()][origin()] || {})) root.setProperty('--' + t, c);
    if (el.querySelector('[data-sq]')) { TOKENS.forEach(fill); wheel(); } else draw();  /* the swatch follows every paint */
  };
  /* The palette Swim is painted with now, read back from the page. */
  const now = (t) => {
    const v = getComputedStyle(document.documentElement).getPropertyValue('--' + t).trim();
    if (!v) return null;  /* not painted yet */
    return v.startsWith('#') ? rgb(v) : v.match(/\d+(\.\d+)?/g).slice(0, 3).map(Number);
  };

  /* ---------------------------------------------------------------------------- the panel */
  const el = document.createElement('div');
  el.id = 'palettelab';
  document.head.insertAdjacentHTML('beforeend', `<style>
    /* Pure black in dark mode, pure white in light, so the swatch is judged against no colour at all. */
    #palettelab { --lab-bg: #000; --lab-fg: #E6E6E6; --lab-field: #1C1C1E; --lab-edge: #38383A; --lab-mu: #8E8E93; --lab-strong: #FFF; }
    #palettelab.light { --lab-bg: #FFF; --lab-fg: #1C1C1E; --lab-field: #F2F2F4; --lab-edge: #D1D1D6; --lab-mu: #6E6E73; --lab-strong: #000; }
    #palettelab { position: fixed; z-index: 9999; max-width: calc(100vw - 32px); overflow: auto; background: var(--lab-bg); color: var(--lab-fg);
      border: 1px solid var(--lab-edge); border-radius: 10px; box-shadow: 0 12px 40px rgba(0,0,0,.45); font: 11px/1.5 'IBM Plex Mono', ui-monospace, monospace; }
    #palettelab[hidden] { display: none; }
    #palettelab header { display: flex; align-items: center; gap: 10px; padding: 8px 12px; border-bottom: 1px solid var(--lab-edge); cursor: move; }
    #palettelab header b { flex-grow: 1; font-weight: 500; }
    #palettelab button { font: inherit; color: inherit; background: var(--lab-field); border: 1px solid var(--lab-edge); border-radius: 5px; min-height: 0; padding: 2px 7px; cursor: pointer; }
    #palettelab .origins { display: flex; gap: 8px; padding: 10px 12px; }
    #palettelab .origins button { width: 26px; height: 26px; padding: 0; border-radius: 50%; border: 2px solid transparent; }
    #palettelab .origins button.cur { border-color: var(--lab-strong); }
    #palettelab .swatch { display: grid; grid-template-columns: 44px repeat(${TOKENS.length}, 82px); gap: 0 4px; padding: 4px 12px 12px; }
    #palettelab .swatch > span { color: var(--lab-mu); white-space: nowrap; }
    #palettelab .head { display: flex; align-items: center; gap: 2px; margin-bottom: 3px; }
    #palettelab .head input { width: 100%; min-width: 0; font: inherit; color: var(--lab-fg); text-align: center; background: transparent;
      border: 1px solid transparent; border-radius: 4px; padding: 1px 2px; }
    #palettelab .head input:hover, #palettelab .head input:focus { border-color: var(--lab-edge); background: var(--lab-field); outline: none; }
    #palettelab .head .dot { display: none; font-style: normal; color: var(--lab-strong); cursor: pointer; }
    #palettelab .head.edited .dot { display: inline; }
    #palettelab label.sq { display: block; height: 44px; border-radius: 4px; cursor: grab; position: relative; margin-bottom: 4px; }
    #palettelab label.sq.moving { opacity: .35; }
    #palettelab label.sq.over { box-shadow: -4px 0 0 var(--lab-strong); }
    #palettelab label.sq.over.after { box-shadow: 4px 0 0 var(--lab-strong); }
    #palettelab label.sq input { position: absolute; inset: 0; opacity: 0; cursor: pointer; width: 100%; height: 100%; }
    #palettelab .v { text-align: center; white-space: nowrap; }
    #palettelab .gap { margin-top: 6px; }
    #palettelab .body { display: flex; align-items: flex-start; }
    #palettelab .body > .main { flex: none; }
    #palettelab aside { flex: none; padding: 10px 12px; border-left: 1px solid var(--lab-edge); align-self: stretch; }
    #palettelab aside .spaces { display: flex; gap: 4px; margin-bottom: 8px; }
    #palettelab aside .spaces button.cur { background: var(--lab-strong); color: var(--lab-bg); }
    #palettelab aside canvas { display: block; width: 260px; height: 260px; cursor: crosshair; touch-action: none; }
    #palettelab aside .note { color: var(--lab-mu); max-width: 260px; margin-top: 6px; }
    #palettelab footer { padding: 10px 12px 12px; border-top: 1px solid var(--lab-edge); display: grid; gap: 6px; }
    #palettelab .saved { display: grid; grid-template-columns: 44px repeat(${TOKENS.length}, 82px) auto; gap: 0 4px; align-items: center; }
    #palettelab .saved > input { grid-column: 1 / -1; justify-self: start; font: inherit; color: var(--lab-fg); background: transparent;
      border: 1px solid transparent; border-radius: 4px; padding: 1px 4px; margin-top: 4px; }
    #palettelab .saved > input:hover, #palettelab .saved > input:focus { border-color: var(--lab-edge); background: var(--lab-field); outline: none; }
    #palettelab .saved > span { color: var(--lab-mu); white-space: nowrap; }
    #palettelab .saved.on > input { font-weight: 600; }
    #palettelab .saved label { display: block; height: 22px; border-radius: 3px; position: relative; cursor: pointer; }
    #palettelab .saved label input { position: absolute; inset: 0; opacity: 0; cursor: pointer; width: 100%; height: 100%; }
    #palettelab .saved .acts { display: flex; gap: 4px; }
  </style>`);
  document.body.append(el);

  const ROWS = ['HSL', 'HSV', 'HWB', 'HSL Δ', 'HSV Δ', 'HWB Δ'];
  function draw() {
    el.hidden = !L.open;
    el.classList.toggle('light', !S.dark);
    if (!L.open) return;
    el.style.left = L.x + 'px'; el.style.top = L.y + 'px';
    const o = origin(), edits = L.edits[mode()][o] || {};
    el.innerHTML = `<header data-drag><b>Palette lab · ${mode()} · ${o}</b>
        <button data-a="reset" title="Forget the changes made to this origin colour, in ${mode()}">Reset</button>
        <button data-a="copy" title="Copy the palette as JSON">Copy</button>
        <button data-a="close" title="Ctrl+Option+P">✕</button></header>
      <div class="body"><div class="main">
      <div class="origins">${(S.bank || []).map((c) => `<button class="${c.toLowerCase() === L.origin.toLowerCase() ? 'cur' : ''}" data-c="${c}" style="background:${c}" title="${c}"></button>`).join('')}</div>
      <div class="swatch">
        <span></span>${L.order.map((t) => `<div class="head ${edits[t] ? 'edited' : ''}" data-head="${t}"><input data-name="${t}" value="${(L.names[t] || t).replace(/"/g, '&quot;')}" placeholder="${t}" title="Swim calls it --${t}. Write to rename it." aria-label="Name of ${t}" spellcheck="false"><i class="dot" data-undo="${t}" title="Changed by hand. Click to undo.">●</i></div>`).join('')}
        <span></span>${L.order.map((t) => `<label class="sq" data-sq="${t}" title="Click to change it, drag to move it"><input type="color" data-t="${t}" aria-label="${L.names[t] || t}"></label>`).join('')}
        ${ROWS.map((r, i) => `<span class="${i === 3 ? 'gap' : ''}">${r}</span>${L.order.map((t) => `<span class="v ${i === 3 ? 'gap' : ''}" data-v="${t}"></span>`).join('')}`).join('')}
      </div>
      <footer>${L.swatches.map((w) => `<div class="saved ${w.id === L.active ? 'on' : ''}" data-w="${w.id}">
          <input data-wname value="${w.name.replace(/"/g, '&quot;')}" aria-label="Name of the swatch" spellcheck="false" title="Write to rename it">
          <span title="Made from ${w.origin}, in ${w.mode} mode"><i style="display:inline-block;width:9px;height:9px;border-radius:50%;background:${w.origin}"></i> ${w.mode}</span>
          ${L.order.map((t) => `<label style="background:${w.colours[t]}" title="${L.names[t] || t} ${w.colours[t]}"><input type="color" data-wt="${t}" value="${w.colours[t].toLowerCase()}" aria-label="${L.names[t] || t}"></label>`).join('')}
          <span class="acts"><button data-wa="use" title="Paint Swim with it">Use</button><button data-wa="update" title="Replace it with the swatch above">Update</button><button data-wa="delete" title="Delete it">✕</button></span>
        </div>`).join('')}
        <div><button data-a="save">Save as a new swatch</button></div></footer></div>
      <aside><div class="spaces">${Object.keys(FROM).map((k) => `<button data-space="${k}" class="${k === L.space ? 'cur' : ''}">${k}</button>`).join('')}</div>
        <canvas width="${WHEEL * devicePixelRatio}" height="${WHEEL * devicePixelRatio}" aria-label="Colour wheel"></canvas>
        <div class="note">${L.space === 'HWB' ? 'Angle: hue. Centre: white, edge: no white. Blackness stays.' : `Angle: hue. Distance: saturation. ${L.space === 'HSL' ? 'Lightness' : 'Value'} stays.`}
          Drag the ring, the origin, to move them all.</div></aside></div>`;
    TOKENS.forEach(fill); wheel();
  }
  /* One column: its colour, its picker and its six lines, from what Swim is painted with. */
  function fill(t) {
    const c = now(t);
    if (!c) return;
    const h = hex(c), lns = lines(c, rgb(origin()));
    el.querySelector(`[data-sq="${t}"]`).style.background = h;
    const input = el.querySelector(`input[data-t="${t}"]`);
    if (document.activeElement !== input) input.value = h.toLowerCase();
    el.querySelectorAll(`[data-v="${t}"]`).forEach((s, i) => { s.textContent = lns[i]; });
    el.querySelector(`[data-sq="${t}"]`).title = `${h} · click to change it, drag to move it`;
  }

  /* --------------------------------------------------------------------------------- the wheel */
  const WHEEL = 260, R = WHEEL / 2 - 12;
  const backs = {};  /* the wheel's colours, drawn once per space: HSL at half lightness, HSV at full value, HWB with no black */
  function back(space, size) {
    const key = space + size;
    if (backs[key]) return backs[key];
    const img = new ImageData(size, size), c = size / 2, r = (R / WHEEL) * size;
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
      const dx = x - c, dy = y - c, d = Math.hypot(dx, dy) / r;
      if (d > 1) continue;
      const h = (Math.atan2(dy, dx) * 180 / Math.PI + 360) % 360, k = (y * size + x) * 4;
      const px = space === 'HWB' ? FROM.HWB(h, (1 - d) * 100, 0) : FROM[space](h, d * 100, space === 'HSL' ? 50 : 100);
      img.data.set([...px.map(Math.round), 255], k);
    }
    return (backs[key] = img);
  }
  /* Where a colour sits on the wheel, and the colour a place on the wheel gives, the third channel kept. */
  const radial = (v) => (L.space === 'HWB' ? 1 - v / 100 : v / 100);
  const at = (c) => { const [h, v] = spaces(c)[L.space], a = h * Math.PI / 180, d = radial(v) * R; return [WHEEL / 2 + Math.cos(a) * d, WHEEL / 2 + Math.sin(a) * d]; };
  const place = (x, y) => {
    const dx = x - WHEEL / 2, dy = y - WHEEL / 2, d = Math.min(1, Math.hypot(dx, dy) / R);
    return [(Math.atan2(dy, dx) * 180 / Math.PI + 360) % 360, L.space === 'HWB' ? (1 - d) * 100 : d * 100];
  };
  function wheel() {
    const cv = el.querySelector('aside canvas');
    if (!cv) return;
    const k = devicePixelRatio, g = cv.getContext('2d');
    g.putImageData(back(L.space, cv.width), 0, 0);
    g.save(); g.scale(k, k);
    const strong = S.dark ? '#FFF' : '#000', o = rgb(origin()), [ox, oy] = at(o);
    g.lineWidth = 1; g.strokeStyle = strong; g.globalAlpha = 0.35;
    for (const t of TOKENS) { const c = now(t); if (!c) continue; const [x, y] = at(c); g.beginPath(); g.moveTo(ox, oy); g.lineTo(x, y); g.stroke(); }
    g.globalAlpha = 1; g.font = '9px "IBM Plex Mono", monospace';
    for (const t of TOKENS) {
      const c = now(t); if (!c) continue;
      const [x, y] = at(c);
      g.beginPath(); g.arc(x, y, 5, 0, 7); g.fillStyle = hex(c); g.fill(); g.lineWidth = 1.5; g.strokeStyle = strong; g.stroke();
      g.fillStyle = strong; g.fillText(L.names[t] || t, x + 7, y + 3);
    }
    g.beginPath(); g.arc(ox, oy, 10, 0, 7); g.lineWidth = 3; g.strokeStyle = strong; g.stroke();
    g.beginPath(); g.arc(ox, oy, 10, 0, 7); g.lineWidth = 1; g.strokeStyle = S.dark ? '#000' : '#FFF'; g.stroke();
    g.restore();
  }
  /* The colours as Swim would paint them from an origin, so that only what differs is kept as a change by hand. */
  function settle(o, colours) {
    base(o);
    const own = current();
    L.origin = o;
    L.edits[mode()][o] = Object.fromEntries(TOKENS.filter((t) => colours[t] !== own[t]).map((t) => [t, colours[t]]));
  }
  /* Dragging on the wheel. The origin's ring wins where it covers a point; else the nearest point within reach. */
  function grab(e) {
    const cv = e.target.closest('aside canvas');
    if (!cv || e.button !== 0) return;
    e.preventDefault();
    const box = cv.getBoundingClientRect(), xy = (ev) => [(ev.clientX - box.left) * WHEEL / box.width, (ev.clientY - box.top) * WHEEL / box.height];
    const [px, py] = xy(e), start = current(), o0 = origin(), so = spaces(rgb(o0))[L.space];
    const near = (c, r) => { const [x, y] = at(rgb(c)); return Math.hypot(x - px, y - py) <= r; };
    let t = near(o0, 11) ? 'origin' : null;
    if (!t) t = TOKENS.filter((k) => near(start[k], 8)).sort((a, b) => { const d = (k) => { const [x, y] = at(rgb(start[k])); return Math.hypot(x - px, y - py); }; return d(a) - d(b); })[0];
    if (!t) return;
    const made = new Set(), had = new Set(Object.keys(L.edits[mode()]));
    const move = (ev) => {
      const [h, v] = place(...xy(ev));
      if (t !== 'origin') {
        const [, , w] = spaces(rgb(start[t]))[L.space];
        (L.edits[mode()][o0] ||= {})[t] = hex(FROM[L.space](h, v, w));
        chrome(); return;
      }
      /* every colour keeps its difference from the origin: the hue turns by as much, the second channel shifts by as much */
      const dh = h - so[0], dv = v - so[1], colours = {};
      for (const k of TOKENS) { const [ch, cv2, cw] = spaces(rgb(start[k]))[L.space]; colours[k] = hex(FROM[L.space]((ch + dh + 360) % 360, clamp(cv2 + dv), cw)); }
      const o = hex(FROM[L.space](h, v, so[2]));
      settle(o, colours);
      if (!had.has(o)) made.add(o);
      for (const m of made) if (m !== o) { delete L.edits[mode()][m]; made.delete(m); }
      chrome();
      const title = el.querySelector('header b'); if (title) title.textContent = `Palette lab · ${mode()} · ${o}`;
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', () => { window.removeEventListener('pointermove', move); keep(); draw(); }, { once: true });
  }
  el.addEventListener('pointerdown', grab);

  /* -------------------------------------------------------------------------------- events */
  const swatch = (node) => L.swatches.find((w) => w.id === node.closest('[data-w]')?.dataset.w);
  /* The swatch above, as it is painted now. */
  const current = () => Object.fromEntries(TOKENS.map((t) => [t, hex(now(t))]));
  /* Using a swatch puts Swim in its mode, on its origin colour, with its colours as the changes made by hand. */
  function use(w) {
    if (mode() !== w.mode) { S.dark = w.mode === 'dark'; localStorage.setItem('mode', w.mode); }
    settle(w.origin, w.colours); L.active = w.id;
    keep(); chrome(); draw();
  }
  el.addEventListener('change', (e) => {
    if (e.target.dataset.wname !== undefined) { const w = swatch(e.target); w.name = e.target.value.trim() || w.name; e.target.value = w.name; keep(); return; }
    const t = e.target.dataset.name;
    if (!t) return;
    const name = e.target.value.trim();
    if (name && name !== t) L.names[t] = name; else { delete L.names[t]; e.target.value = t; }
    keep();
  });
  el.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.target.dataset.name || e.target.dataset.wname !== undefined)) e.target.blur(); });
  el.addEventListener('input', (e) => {
    const wt = e.target.dataset.wt;
    if (wt) {  /* a colour of a saved swatch: changed there, and in Swim too if it is the one in use */
      const w = swatch(e.target), c = e.target.value.toUpperCase();
      w.colours[wt] = c; e.target.parentNode.style.background = c;
      if (w.id === L.active && w.mode === mode() && w.origin === origin()) { (L.edits[w.mode][w.origin] ||= {})[wt] = c; chrome(); }
      keep(); return;
    }
    const t = e.target.dataset.t;
    if (!t) return;
    const ed = L.edits[mode()], o = origin();
    (ed[o] = ed[o] || {})[t] = e.target.value.toUpperCase();
    keep(); chrome();
    el.querySelector(`[data-head="${t}"]`).classList.add('edited');
  });
  /* Dragging a colour box moves its column: it goes before the box it is dropped on, or after it past its middle.
     A drag that moved does not open the picker. */
  let dragged = false;
  el.addEventListener('pointerdown', (e) => {
    const box = e.target.closest('[data-sq]');
    if (!box || e.button !== 0) return;
    const t = box.dataset.sq, x0 = e.clientX, y0 = e.clientY;
    let to = null, after = false;
    dragged = false;
    const clear = () => el.querySelectorAll('.sq.over').forEach((b) => b.classList.remove('over', 'after'));
    const move = (ev) => {
      if (!dragged && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 5) return;
      dragged = true; box.classList.add('moving'); clear();
      const at = document.elementFromPoint(ev.clientX, ev.clientY)?.closest('#palettelab [data-sq],#palettelab [data-head],#palettelab [data-v]');
      to = at ? (at.dataset.sq || at.dataset.head || at.dataset.v) : null;
      if (!to || to === t) { to = null; return; }
      const r = el.querySelector(`[data-sq="${to}"]`), rect = r.getBoundingClientRect();
      after = ev.clientX > rect.left + rect.width / 2;
      r.classList.add('over'); r.classList.toggle('after', after);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', () => {
      window.removeEventListener('pointermove', move);
      if (!dragged) return;
      if (to) {
        L.order.splice(L.order.indexOf(t), 1);
        L.order.splice(L.order.indexOf(to) + (after ? 1 : 0), 0, t);
        keep();
      }
      draw();
    }, { once: true });
  });
  el.addEventListener('click', (e) => {
    if (dragged && e.target.closest('[data-sq]')) { e.preventDefault(); dragged = false; return; }
    const u = e.target.closest('[data-undo]')?.dataset.undo, ed = L.edits[mode()][origin()];
    if (u) { if (ed) delete ed[u]; keep(); chrome(); draw(); return; }
    const b = e.target.closest('button');
    if (!b) return;
    const wa = b.dataset.wa, w = wa && swatch(b);
    if (wa === 'use') return use(w);
    if (wa === 'update') { Object.assign(w, { origin: origin(), mode: mode(), colours: current() }); L.active = w.id; keep(); draw(); return; }
    if (wa === 'delete') { if (confirm(`Delete the swatch "${w.name}"?`)) { L.swatches = L.swatches.filter((x) => x !== w); keep(); draw(); } return; }
    if (b.dataset.space) { L.space = b.dataset.space; keep(); draw(); return; }
    if (b.dataset.c) { L.origin = L.origin.toLowerCase() === b.dataset.c.toLowerCase() ? '' : b.dataset.c; keep(); chrome(); draw(); return; }
    const a = b.dataset.a;
    if (a === 'close') { L.open = false; keep(); chrome(); draw(); }
    else if (a === 'save') {
      const w = { id: Date.now().toString(36), name: `Swatch ${L.swatches.length + 1}`, origin: origin(), mode: mode(), colours: current() };
      L.swatches.push(w); L.active = w.id; keep(); draw();
      el.querySelector(`[data-w="${w.id}"] [data-wname]`).select();
    }
    else if (a === 'reset') { delete L.edits[mode()][origin()]; keep(); chrome(); draw(); }
    else if (a === 'copy') {
      const o = origin(), out = { origin: o, mode: mode(), palette: Object.fromEntries(L.order.map((t) => { const c = now(t), l = lines(c, rgb(o)); return [t, { name: L.names[t] || t, hex: hex(c), hsl: l[0], hsv: l[1], hwb: l[2], dhsl: l[3], dhsv: l[4], dhwb: l[5] }]; })) };
      navigator.clipboard.writeText(JSON.stringify(out, null, 2)).then(() => { b.textContent = 'Copied'; setTimeout(() => { b.textContent = 'Copy'; }, 1200); });
    }
  });
  el.addEventListener('pointerdown', (e) => {
    if (!e.target.closest('[data-drag]') || e.target.closest('button')) return;
    const dx = e.clientX - L.x, dy = e.clientY - L.y;
    const move = (ev) => { L.x = Math.max(0, ev.clientX - dx); L.y = Math.max(0, ev.clientY - dy); el.style.left = L.x + 'px'; el.style.top = L.y + 'px'; };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', () => { window.removeEventListener('pointermove', move); keep(); }, { once: true });
  });
  window.addEventListener('keydown', (e) => {
    if (e.ctrlKey && e.altKey && e.code === 'KeyP') { e.preventDefault(); L.open = !L.open; keep(); chrome(); draw(); }
  });
  /* Follow the app: another workspace, or dark and light, repaints through applyTheme; the swatch follows. */
  window.addEventListener('hashchange', () => setTimeout(draw, 0));
  document.addEventListener('click', (e) => { if (e.target.closest('#mode')) setTimeout(draw, 0); });
  setTimeout(draw, 0);
})();
