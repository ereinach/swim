/* Life: the interface's small visual vocabulary, taken from Conway's Game of Life.
   A state is a classic pattern: working is a blinker, waiting a beacon, thinking a toad,
   asking (an agent held on a permission) a fast toad,
   idle a beehive, done a block, sending a glider, needs-you a pulsar, failed cells dying out.
   An agent's avatar is a pattern seeded by its name: still while idle, alive while it works
   (or while hovered), played forward then back so it loops without a jump.
   The wordmark is the name drawn in cells, played forward and back as far as the mouse travels.
   Cells are slightly rounded squares in currentColor; dead cells show only on a board.
   One clock moves everything on screen, and stops under reduced motion. */
const Life = (() => {
  const step = (g, w, h, wrap) => {
    const n = new Uint8Array(w * h);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      let s = 0;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        if (!dx && !dy) continue;
        let X = x + dx, Y = y + dy;
        if (wrap) { X = (X + w) % w; Y = (Y + h) % h; } else if (X < 0 || Y < 0 || X >= w || Y >= h) continue;
        s += g[Y * w + X];
      }
      n[y * w + x] = s === 3 || (s === 2 && g[y * w + x]) ? 1 : 0;
    }
    return n;
  };
  const parse = (rows, w, h) => {
    const g = new Uint8Array(w * h);
    rows.forEach((r, y) => [...r].forEach((c, x) => { if (c === 'X') g[y * w + x] = 1; }));
    return g;
  };
  /* [width, height, seed, generations, ticks per generation, wraps, generations held at the end] */
  const SPEC = {
    working: [3, 3, ['', 'XXX'], 2, 4],
    thinking: [4, 4, ['', '.XXX', 'XXX.'], 2, 3],
    waiting: [4, 4, ['XX', 'XX', '..XX', '..XX'], 2, 3],
    asking: [4, 4, ['', '.XXX', 'XXX.'], 2, 2],
    idle: [4, 3, ['.XX.', 'X..X', '.XX.'], 1, 1],
    done: [2, 2, ['XX', 'XX'], 1, 1],
    sending: [6, 6, ['.X', '..X', 'XXX'], 24, 2, true],
    needs: [15, 15, ['', '...XXX...XXX', '', '.X....X.X....X', '.X....X.X....X', '.X....X.X....X', '...XXX...XXX', '',
      '...XXX...XXX', '.X....X.X....X', '.X....X.X....X', '.X....X.X....X', '', '...XXX...XXX'], 3, 3],
    failed: [3, 3, ['X', '.X', '..X'], 3, 4, false, 4],
    /* The classic shapes, by name, for the soup's counts. */
    loaf: [4, 4, ['.XX.', 'X..X', '.X.X', '..X.'], 1, 1], boat: [3, 3, ['XX.', 'X.X', '.X.'], 1, 1],
    ship: [3, 3, ['XX.', 'X.X', '.XX'], 1, 1], tub: [3, 3, ['.X.', 'X.X', '.X.'], 1, 1],
    pond: [4, 4, ['.XX.', 'X..X', 'X..X', '.XX.'], 1, 1],
  };
  const SAME = { block: 'done', beehive: 'idle', blinker: 'working', toad: 'thinking', beacon: 'waiting', glider: 'sending' };
  const STATES = {};
  for (const [k, [w, h, seed, n, every, wrap, hold]] of Object.entries(SPEC)) {
    let g = parse(seed, w, h);
    const frames = [];
    for (let i = 0; i < n; i++) { frames.push(g); g = step(g, w, h, wrap); }
    for (let i = 0; i < (hold || 0); i++) frames.push(frames[frames.length - 1]);
    STATES[k] = { w, h, frames, every };
  }
  for (const k in SAME) STATES[k] = STATES[SAME[k]];

  /* Avatars: a 16 by 16 board, seeded with a mirrored soup from the name. Of up to 60 seeds the
     first that stays alive, keeps changing and does not overflow is kept, so every name gets
     a pattern that lasts, and always the same one. */
  const N = 16, LEN = 48, SETTLE = 3, AV = {};
  const hash = (s) => { let h = 2166136261; for (const c of s) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; };
  const rng = (seed) => () => {
    seed = seed + 0x6D2B79F5 | 0;
    let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
  const same = (a, b) => a.every((v, i) => v === b[i]);
  function avatarFrames(name) {
    let best = null, bestScore = -1;
    for (let k = 0; k < 60; k++) {
      const r = rng(hash(name.toLowerCase() + '/' + k)), d = 0.36 + r() * 0.14;
      let g = new Uint8Array(N * N);
      for (let y = 4; y < 12; y++) for (let x = 4; x < 8; x++) if (r() < d) g[y * N + x] = g[y * N + (N - 1 - x)] = 1;
      const fs = [];
      let lo = 1e9, hi = 0, moves = 0;
      for (let i = 0; i < SETTLE + LEN; i++) {
        const n = step(g, N, N, true);
        if (i >= SETTLE) {
          fs.push(g);
          const p = g.reduce((a, b) => a + b, 0);
          lo = Math.min(lo, p); hi = Math.max(hi, p);
          if (!same(g, n)) moves++;
        }
        g = n;
      }
      const L = fs.length, settled = same(fs[L - 1], fs[L - 2]) || same(fs[L - 1], fs[L - 3]);
      const score = (lo >= 10) + (hi <= 110) + (moves > LEN * 0.85) + !settled + Math.min(1, (hi - lo) / 40);
      if (score > bestScore) { bestScore = score; best = fs; }
      if (score >= 4.6) break;
    }
    return best;
  }
  const avatar = (name) => AV[name] || (AV[name] = { frames: avatarFrames(name), t: 0, dir: 1, on: false });

  const svg = (w, h, cell, rx, g, board) => {
    let s = '';
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      s += `<rect x="${x * 10 + (10 - cell) / 2}" y="${y * 10 + (10 - cell) / 2}" width="${cell}" height="${cell}" rx="${rx}" fill-opacity="${g[y * w + x] ? 1 : board}"/>`;
    }
    return `<svg viewBox="0 0 ${w * 10} ${h * 10}" aria-hidden="true" fill="currentColor">${s}</svg>`;
  };
  const DEAD = 0.1;
  /* A state, as an inline icon. `size` is in pixels, or `cell`, the size of one cell, so that shapes side by side
     keep their proportions; `board` shows the dead cells too. */
  function icon(kind, { size = 12, cell = 0, board = false, label = '' } = {}) {
    const st = STATES[kind];
    if (cell) size = cell * Math.max(st.w, st.h);
    return `<span class="life" data-life="${kind}" data-board="${board ? 1 : 0}" style="--s:${size}px"${label ? ` role="img" aria-label="${label}"` : ''}>${svg(st.w, st.h, 8.6, 2, st.frames[0], board ? DEAD : 0)}</span>`;
  }
  /* An agent's avatar. `live` while the agent works. */
  function face(name, { size = 18, live = false, board = false } = {}) {
    const a = avatar(name);
    const esc = String(name).replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
    return `<span class="life avatar${live ? ' live' : ''}" data-avatar="${esc}" data-board="${board ? 1 : 0}" style="--s:${size}px" role="img" aria-label="${esc}">${svg(N, N, 8, 1.8, a.frames[a.t], board ? DEAD : 0)}</span>`;
  }

  /* The wordmark: "Swim" drawn cell by cell after IBM Plex Sans Bold, a capital S ten rows tall,
     lowercase seven rows on the same baseline, the i's dot above them. [top row, rows] each. */
  const GLYPHS = [
    [0, ['..XXXX..', '.XXXXXXX', 'XXX...XX', 'XXX.....', '.XXXXX..', '..XXXXX.', '.....XXX', 'XX...XXX', 'XXXXXXX.', '..XXXX..']],
    [3, ['XX...XX...XX', 'XX..XXXX..XX', '.XX.XXXX.XX.', '.XXXX..XXXX.', '..XXX..XXX..', '..XX....XX..', '..XX....XX..']],
    [0, ['XX', 'XX', '..', 'XX', 'XX', 'XX', 'XX', 'XX', 'XX', 'XX']],
    [3, ['XXXXX.XXX.', 'XXXXXXXXXX', 'XX..XX..XX', 'XX..XX..XX', 'XX..XX..XX', 'XX..XX..XX', 'XX..XX..XX']],
  ];
  /* The board keeps PAD dead cells around the name, room for the pattern to grow into. */
  const PAD = 2, LOGO = (() => {
    const w = GLYPHS.reduce((a, [, r]) => a + r[0].length + 1, -1) + PAD * 2,
      h = Math.max(...GLYPHS.map(([top, r]) => top + r.length)) + PAD * 2, g = new Uint8Array(w * h);
    let x0 = PAD;
    for (const [top, rows] of GLYPHS) {
      rows.forEach((r, y) => [...r].forEach((c, x) => { if (c === 'X') g[(PAD + top + y) * w + x0 + x] = 1; }));
      x0 += rows[0].length + 1;
    }
    const frames = [g];
    for (let i = 1; i < 8; i++) frames.push(step(frames[i - 1], w, h, false));
    return { w, h, frames, p: 0, travel: 0, moved: 0 };
  })();
  /* Generations follow the mouse: one per TRAVEL pixels it moves, forward then back so it loops.
     Once the mouse rests, the name plays itself back to the start. */
  const TRAVEL = 28, REST = 1200;
  const logoFrame = () => { const L = LOGO.frames.length; return LOGO.p < L ? LOGO.p : 2 * (L - 1) - LOGO.p; };
  /* The wordmark. `cell` is the size of one cell in pixels. */
  function logo({ cell = 2 } = {}) {
    const { w, h, frames } = LOGO;
    return `<span class="logo" data-logo role="img" aria-label="Swim" style="margin:${-PAD * cell}px">`
      + svg(w, h, 8, 2, frames[logoFrame()], 0).replace('<svg ', `<svg width="${w * cell}" height="${h * cell}" `) + '</span>';
  }

  /* Numbers drawn in cells, three wide and five tall, for the dashboard's figures. `board` shows the dead cells. */
  const DIGITS = ['XXXX.XX.XX.XXXX', '.X.XX..X..X.XXX', 'XXX..XXXXX..XXX', 'XXX..XXXX..XXXX', 'X.XX.XXXX..X..X',
    'XXXX..XXX..XXXX', 'XXXX..XXXX.XXXX', 'XXX..X..X..X..X', 'XXXX.XXXXX.XXXX', 'XXXX.XXXX..XXXX'];
  function digits(text, { cell = 6, board = true } = {}) {
    const ds = [...String(text)].filter((c) => c >= '0' && c <= '9'), w = ds.length * 4 - 1, g = new Uint8Array(w * 5);
    ds.forEach((d, i) => [...DIGITS[d]].forEach((c, k) => { if (c === 'X') g[Math.floor(k / 3) * w + i * 4 + k % 3] = 1; }));
    return `<span class="digits" role="img" aria-label="${ds.join('')}">`
      + svg(w, 5, 8.6, 2, g, board ? DEAD : 0).replace('<svg ', `<svg width="${w * cell}" height="${5 * cell}" `) + '</span>';
  }

  const paint = (el, g) => {
    const cells = el._cells || (el._cells = el.querySelectorAll('rect')), dead = el.dataset.board === '1' ? DEAD : 0;
    for (let i = 0; i < cells.length; i++) {
      const v = g[i] ? 1 : dead;
      if (cells[i]._v !== v) { cells[i].setAttribute('fill-opacity', v); cells[i]._v = v; }
    }
  };
  let gen = 0;
  function tick() {
    if (document.hidden) return;
    gen++;
    document.querySelectorAll('.life[data-life]').forEach((el) => {
      const st = STATES[el.dataset.life];
      if (!st || st.frames.length < 2) return;
      const i = Math.floor(gen / st.every) % st.frames.length;
      if (el._i !== i) { el._i = i; paint(el, st.frames[i]); }
    });
    const els = [...document.querySelectorAll('.life[data-avatar]')];
    for (const a of Object.values(AV)) a.on = false;
    els.forEach((el) => { if (el.classList.contains('live') || el.matches(':hover')) avatar(el.dataset.avatar).on = true; });
    if (gen % 2) return;
    for (const a of Object.values(AV)) {
      if (a.on) {
        if (a.t + a.dir >= a.frames.length || a.t + a.dir < 0) a.dir *= -1;
        a.t += a.dir;
      } else if (a.t) { a.t = 0; a.dir = 1; }
    }
    els.forEach((el) => { const a = avatar(el.dataset.avatar); if (el._t !== a.t) { el._t = a.t; paint(el, a.frames[a.t]); } });
  }
  function tickLogo() {
    if (!LOGO.p || Date.now() - LOGO.moved < REST) return;
    LOGO.p = logoFrame() - 1;
    paintLogo();
  }
  function paintLogo() {
    const g = LOGO.frames[logoFrame()];
    document.querySelectorAll('[data-logo]').forEach((el) => paint(el, g));
  }
  let mx = null, my = 0;
  function moved(e) {
    /* A jump, such as the mouse leaving the window and coming back elsewhere, counts as a short move. */
    if (mx !== null) LOGO.travel += Math.min(120, Math.hypot(e.clientX - mx, e.clientY - my));
    mx = e.clientX; my = e.clientY; LOGO.moved = Date.now();
    if (LOGO.travel < TRAVEL) return;
    const n = Math.floor(LOGO.travel / TRAVEL);
    LOGO.travel -= n * TRAVEL;
    LOGO.p = (LOGO.p + n) % (2 * (LOGO.frames.length - 1));
    paintLogo();
  }
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
    setInterval(() => { tick(); tickLogo(); }, 110);
    addEventListener('pointermove', moved, { passive: true });
    document.documentElement.addEventListener('pointerleave', () => { mx = null; });
  }
  return { icon, face, logo, digits, step };
})();
