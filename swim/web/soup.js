/* Soup: Life over the whole window, two of the easter eggs (docs/VISION.md, "2% unhinged").
   The screensaver: after two minutes with no key and no mouse in the window, a primordial soup fills the screen.
   Its background dissolves in at once, then its cells fade in one by one, at random, over a second and a half;
   only then does it start to live.
   Any activity fades it away, its background first and then its cells; the key that wakes it does nothing else.
   The editor: a double click on the wordmark opens a board to paint. Space runs or pauses, Left goes back
   a generation, Right speeds up (and wraps to the slowest), Down clears, Escape closes.
   Both wear Zero's palette, whatever the workspace, and count the classic shapes at the bottom, each by its icon:
   the screensaver every one that arose since it came up, the editor those on the board now. While the soup is up, screen time is not counted
   (dashboard.js asks `Soup.on()`).
   Above the screensaver's counts, a ticker: the threads that deserve the owner's attention, in every workspace (an
   approval, a block to answer, in focus, a reply not read), each after its workspace's number in its colour. Three at
   most; when there are more, the one shown longest gives way to the next every few seconds. Anything new shows at once:
   the list is read again as soon as the rail's counts change (the pulse), and every 20 seconds anyway. */
const Soup = (() => {
  const IDLE = 120000, BG = 300, INTRO = 1500, FADE = 300, CELLS = { saver: 9, edit: 12 }, KEEP = 500, SPEEDS = [2, 4, 8, 16, 32, 60], SAVER = 2;
  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  let B = null, last = Date.now();

  /* The shapes counted: [name, plural, seed, period]. Every phase of each, in every rotation and mirror, is known. */
  const CATALOG = [
    ['block', 'blocks', ['XX', 'XX'], 1], ['beehive', 'beehives', ['.XX.', 'X..X', '.XX.'], 1],
    ['loaf', 'loaves', ['.XX.', 'X..X', '.X.X', '..X.'], 1], ['boat', 'boats', ['XX.', 'X.X', '.X.'], 1],
    ['ship', 'ships', ['XX.', 'X.X', '.XX'], 1], ['tub', 'tubs', ['.X.', 'X.X', '.X.'], 1],
    ['pond', 'ponds', ['.XX.', 'X..X', 'X..X', '.XX.'], 1], ['blinker', 'blinkers', ['XXX'], 2],
    ['toad', 'toads', ['.XXX', 'XXX.'], 2], ['beacon', 'beacons', ['XX..', 'XX..', '..XX', '..XX'], 2],
    ['glider', 'gliders', ['.X.', '..X', 'XXX'], 4],
  ];
  const T = [(x, y) => [x, y], (x, y) => [-x, y], (x, y) => [x, -y], (x, y) => [-x, -y],
    (x, y) => [y, x], (x, y) => [-y, x], (x, y) => [y, -x], (x, y) => [-y, -x]];
  const canon = (cells) => {
    let best = null;
    for (const t of T) {
      const p = cells.map(([x, y]) => t(x, y)), mx = Math.min(...p.map((q) => q[0])), my = Math.min(...p.map((q) => q[1]));
      const k = p.map(([x, y]) => (y - my) * 64 + x - mx).sort((a, b) => a - b).join(',');
      if (best === null || k < best) best = k;
    }
    return best;
  };
  const SHAPES = new Map(), MAX = 12;
  for (const [name, , seed, period] of CATALOG) {
    let g = new Uint8Array(144);
    seed.forEach((r, y) => [...r].forEach((c, x) => { if (c === 'X') g[(y + 4) * 12 + x + 4] = 1; }));
    for (let i = 0; i < period; i++) {
      const cells = [];
      g.forEach((v, j) => { if (v) cells.push([j % 12, Math.floor(j / 12)]); });
      SHAPES.set(canon(cells), name);
      g = Life.step(g, 12, 12, false);
    }
  }
  /* A shape counts when nothing else lives within two cells of it: then nothing can touch it, and a blinker
     seen once is a blinker for good. Cells two apart are grouped, so a group that matches is alone.
     Returns each shape found, [name, x, y] at its centre. */
  function census(g, w, h) {
    const seen = new Uint8Array(w * h), found = [];
    for (let i = 0; i < g.length; i++) {
      if (!g[i] || seen[i]) continue;
      seen[i] = 1;
      const stack = [[i % w, Math.floor(i / w)]], cells = [];
      while (stack.length) {
        const [x, y] = stack.pop();
        if (cells.length <= MAX) cells.push([x, y]);
        for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) {
          const j = ((y + dy + h) % h) * w + (x + dx + w) % w;
          if (g[j] && !seen[j]) { seen[j] = 1; stack.push([x + dx, y + dy]); }
        }
      }
      const name = cells.length <= MAX && SHAPES.get(canon(cells));
      if (name) found.push([name, cells.reduce((a, c) => a + c[0], 0) / cells.length, cells.reduce((a, c) => a + c[1], 0) / cells.length]);
    }
    return found;
  }
  /* The screensaver's totals: a shape is new unless one of its kind was seen within two cells of it in the last
     few generations, so an oscillator, a glider on its way or a shape brushed by a passer-by counts once. */
  const MEMORY = 8;
  function track() {
    const found = census(B.g, B.w, B.h), near = (a, b) => a[0] === b[0] && Math.abs(a[1] - b[1]) <= 2 && Math.abs(a[2] - b[2]) <= 2;
    for (const f of found) if (!B.seen.some((s) => near(s, f))) B.total[f[0]] = (B.total[f[0]] || 0) + 1;
    B.seen = B.seen.filter((s) => B.gen - s[3] < MEMORY && !found.some((f) => near(s, f))).concat(found.map((f) => [...f, B.gen]));
  }
  const counts = (n) => CATALOG.filter(([name]) => n[name]).map(([name, many]) =>
    `<span>${Life.icon(name, { cell: 3 })}<b>${n[name]}</b> ${n[name] > 1 ? many : name}</span>`).join('');
  function tally() {
    let n = B.total;
    if (B.mode === 'edit') { n = {}; for (const [name] of census(B.g, B.w, B.h)) n[name] = (n[name] || 0) + 1; }
    const html = counts(n), el = B.el.querySelector('.soup-count');
    if (html !== el._html) { el._html = html; el.innerHTML = html; el.hidden = !html; }
  }

  const random = (g, w, h, x0, y0, bw, bh, d) => {
    for (let y = y0; y < y0 + bh; y++) for (let x = x0; x < x0 + bw; x++) if (Math.random() < d) g[((y + h) % h) * w + (x + w) % w] = 1;
  };

  function open(mode) {
    if (B) return;
    const el = overlay('', { cls: 'soup ' + mode, modal: false })   /* a popover: it takes no focus, so the owner's cursor is where they left it */;
    for (const [k, v] of Object.entries(themeOf(null))) el.style.setProperty(k, v);
    el.innerHTML = `<div class="soup-bg"></div><canvas></canvas><div class="soup-foot">${mode === 'saver' ? '<div class="soup-ticker" hidden></div>' : ''}<div class="soup-count" hidden></div></div>${mode === 'edit' ? '<div class="soup-hud"></div>' : ''}`;
    B = { mode, el, cv: el.querySelector('canvas'), hud: el.querySelector('.soup-hud'), w: 0, h: 0, g: new Uint8Array(0),
      hist: [], gen: 0, speed: mode === 'edit' ? 4 : SAVER, running: mode === 'saver', acc: 0, t: performance.now(), paint: -1, counted: 0,
      cell: CELLS[mode], total: {}, seen: [] };
    fit();
    if (mode === 'saver') {
      random(B.g, B.w, B.h, 0, 0, B.w, B.h, 0.3);
      /* Each cell's moment to appear, after the background. */
      B.intro = { start: B.t + BG, at: Float32Array.from(B.g, () => Math.random() * (INTRO - FADE)) };
    }
    if (mode === 'saver') ticker(B);
    if (mode === 'edit') {
      if (document.activeElement) document.activeElement.blur();
      B.cv.addEventListener('pointerdown', down);
      B.cv.addEventListener('pointermove', drag);
      el.addEventListener('click', (e) => { if (e.target.closest('[data-close]')) close(); });
    }
    hud();
    requestAnimationFrame(frame);
  }
  function close() { if (B) { clearInterval(B.news); B.el.remove(); B = null; } }

  /* The ticker. A thread deserves attention when no agent works on it and it waits on the owner, is in focus, or
     holds a reply not read. Slots keep their place; each knows since when it shows what it shows. */
  const SLOTS = 3, TURN = 8000, AGAIN = 20000;
  const why = (t) => t.approval ? `approval: ${t.approval}` : t.focus || (t.needs_you ? 'waits on you' : 'new reply');
  const worth = (t) => !t.running && (t.approval || t.needs_you || t.focus || (t.unread && t.agent));
  function ticker(b) {
    const T = b.ticker = { pool: [], slots: [], seen: null, next: 0, spaces: {}, rail: '', asked: 0 };
    const read = async () => {
      T.asked = Date.now(); T.rail = JSON.stringify(S.workspaces || []);
      let data;
      try { data = await (await fetch('/api/mobile')).json(); } catch (err) { return; }
      if (B !== b) return;
      T.spaces = Object.fromEntries((data.workspaces || []).map((w) => [w.id, w]));
      T.pool = (data.threads || []).filter(worth).slice(0, 12);
      const key = (t) => `${t.workspace}/${t.id}`, live = new Set(T.pool.map(key));
      T.slots = T.slots.filter((s) => live.has(key(s.t))).map((s) => ({ ...s, t: T.pool.find((t) => key(t) === key(s.t)) }));
      const fresh = T.seen ? T.pool.filter((t) => T.seen.get(key(t)) !== t.updated) : [];
      T.seen = new Map(T.pool.map((t) => [key(t), t.updated]));
      /* What is new takes the slot shown longest, at once; the first read fills the slots quietly. */
      for (const t of fresh.reverse()) put(t, true);
      for (const t of T.pool) if (T.slots.length < SLOTS && !T.slots.some((s) => key(s.t) === key(t))) T.slots.push({ t, at: Date.now(), new: true });
      draw();
    };
    const put = (t, hot) => {
      const key = (x) => `${x.workspace}/${x.id}`, same = T.slots.find((s) => key(s.t) === key(t));
      const slot = same || (T.slots.length < SLOTS ? null : T.slots.reduce((a, s) => (s.at < a.at ? s : a)));
      const row = { t, at: Date.now(), new: true, hot };
      if (slot) T.slots[T.slots.indexOf(slot)] = row; else T.slots.push(row);
    };
    const turn = () => {
      const key = (x) => `${x.workspace}/${x.id}`, out = T.pool.filter((t) => !T.slots.some((s) => key(s.t) === key(t)));
      if (!out.length) return;
      put(out[T.next++ % out.length], false);
      draw();
    };
    const draw = () => {
      const el = b.el.querySelector('.soup-ticker');
      el.hidden = !T.slots.length;
      el.innerHTML = T.slots.map((s) => {
        const w = T.spaces[s.t.workspace] || {};
        const chip = `background:${pureOf(w.colour)};color:${onPureOf(w.colour)}`;
        return `<div class="row${s.new ? ' in' : ''}${s.hot ? ' hot' : ''}"><span class="num" style="${chip}" title="${esc(w.name || '')}">${esc(w.num || '')}</span>`
          + `<b>${esc(s.t.title || 'Untitled')}</b><span class="why">${esc(why(s.t))}</span></div>`;
      }).join('');
      T.slots.forEach((s) => { s.new = false; });
    };
    let turned = Date.now();
    b.news = setInterval(() => {
      if (B !== b) return;
      if (JSON.stringify(S.workspaces || []) !== T.rail || Date.now() - T.asked > AGAIN) read();
      if (Date.now() - turned > TURN) { turned = Date.now(); turn(); }
    }, 1000);
    read();
  }

  /* The board fills the window; a resize keeps the cells that still fit. */
  function fit() {
    const dpr = devicePixelRatio || 1, W = innerWidth, H = innerHeight, w = Math.ceil(W / B.cell), h = Math.ceil(H / B.cell);
    B.cv.width = W * dpr; B.cv.height = H * dpr;
    B.cv.style.width = W + 'px'; B.cv.style.height = H + 'px';
    B.cv.getContext('2d').setTransform(dpr, 0, 0, dpr, 0, 0);
    if (w === B.w && h === B.h) return;
    const g = new Uint8Array(w * h);
    for (let y = 0; y < Math.min(h, B.h); y++) for (let x = 0; x < Math.min(w, B.w); x++) g[y * w + x] = B.g[y * B.w + x];
    B.g = g; B.w = w; B.h = h; B.hist = [];
  }

  function next() {
    B.hist.push(B.g);
    if (B.hist.length > KEEP) B.hist.shift();
    B.g = Life.step(B.g, B.w, B.h, true);
    B.gen++;
    /* Primordial: now and then, life arises somewhere new, so the soup never settles. */
    if (B.mode === 'saver' && Math.random() < 0.06) random(B.g, B.w, B.h, Math.floor(Math.random() * B.w), Math.floor(Math.random() * B.h), 8, 8, 0.4);
    if (B.mode === 'saver') track();
  }

  function frame(now) {
    if (!B) return;
    const dt = Math.min(250, now - B.t);
    B.t = now;
    if (B.intro && now - B.intro.start > INTRO) B.intro = null;
    if (B.running && !B.intro) {
      B.acc += dt * B.speed / 1000;
      if (B.acc >= 1) { const n = Math.min(4, Math.floor(B.acc)); B.acc -= Math.floor(B.acc); for (let i = 0; i < n; i++) next(); hud(); }
    }
    draw(now);
    if (now - B.counted > 250) { B.counted = now; tally(); }
    requestAnimationFrame(frame);
  }

  function draw(now) {
    const ctx = B.cv.getContext('2d'), css = getComputedStyle(B.el), { w, h, g, cell: CELL } = B, c = CELL - 2;
    ctx.clearRect(0, 0, innerWidth, innerHeight);
    ctx.fillStyle = css.getPropertyValue('--ac').trim() || '#888';
    const cells = (on) => {
      ctx.beginPath();
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (!g[y * w + x] === !on) ctx.roundRect(x * CELL + 1, y * CELL + 1, c, c, 2);
      ctx.fill();
    };
    if (B.mode === 'edit') { ctx.globalAlpha = 0.1; cells(false); }
    if (B.intro) {
      /* Fading in: the cells in four steps of opacity, one path each. */
      const t = now - B.intro.start, at = B.intro.at;
      for (let k = 1; k <= 4; k++) {
        ctx.globalAlpha = k / 4;
        ctx.beginPath();
        for (let i = 0; i < g.length; i++) {
          if (g[i] && Math.min(4, Math.ceil(4 * (t - at[i]) / FADE)) === k) ctx.roundRect((i % w) * CELL + 1, Math.floor(i / w) * CELL + 1, c, c, 2);
        }
        ctx.fill();
      }
      return;
    }
    ctx.globalAlpha = 1;
    cells(true);
  }

  function hud() {
    if (!B || !B.hud) return;
    B.hud.innerHTML = `<b>Gen ${B.gen}</b><span>${B.speed}/s</span><span><kbd>Space</kbd> ${B.running ? 'pause' : 'run'}</span>`
      + `<span><kbd>←</kbd> back</span><span><kbd>→</kbd> faster</span><span><kbd>↓</kbd> clear</span>`
      + `<button data-close aria-label="Close"><kbd>Esc</kbd> close</button>`;
  }

  /* Painting: the first cell decides, a dead cell paints and a live one erases, for the whole stroke. */
  const at = (e) => {
    const x = Math.floor(e.clientX / B.cell), y = Math.floor(e.clientY / B.cell);
    return x >= 0 && y >= 0 && x < B.w && y < B.h ? y * B.w + x : -1;
  };
  function down(e) {
    const i = at(e);
    if (i < 0) return;
    B.cv.setPointerCapture(e.pointerId);
    B.paint = B.g[i] ? 0 : 1;
    B.g[i] = B.paint;
    B.px = e.clientX; B.py = e.clientY;
  }
  function drag(e) {
    if (B.paint < 0 || !e.buttons) { B.paint = -1; return; }
    /* Fill the cells between two moves too, so a fast stroke leaves no gaps. */
    const n = Math.ceil(Math.hypot(e.clientX - B.px, e.clientY - B.py) / (B.cell / 2)) || 1;
    for (let k = 1; k <= n; k++) {
      const i = at({ clientX: B.px + (e.clientX - B.px) * k / n, clientY: B.py + (e.clientY - B.py) * k / n });
      if (i >= 0) B.g[i] = B.paint;
    }
    B.px = e.clientX; B.py = e.clientY;
  }

  function key(e) {
    const k = e.key;
    if (k === 'Escape') close();
    else if (k === ' ') B.running = !B.running;
    else if (k === 'ArrowLeft') { B.running = false; if (B.hist.length) { B.g = B.hist.pop(); B.gen--; } }
    else if (k === 'ArrowRight') B.speed = SPEEDS[(SPEEDS.indexOf(B.speed) + 1) % SPEEDS.length];
    else if (k === 'ArrowDown') { B.g = new Uint8Array(B.w * B.h); B.hist = []; B.gen = 0; B.running = false; }
    else return false;
    hud();
    return true;
  }

  /* Waking: the background goes first, then the cells. */
  function wake() {
    if (!B || B.mode !== 'saver' || B.waking) return;
    B.waking = true;
    B.el.classList.add('wake');
    const el = B.el;
    setTimeout(() => { if (B && B.el === el) close(); }, 1300);
  }

  /* Swim may have several windows (the main one, the exposed projector, the day): the owner at work in one is not away
     in the others. Each says when it last saw them, in the storage they share, every few seconds at most; another
     window's word counts as activity here, and wakes its screensaver. */
  const SEEN = 'soupseen';
  let told = 0;
  const seen = () => Math.max(last, +localStorage.getItem(SEEN) || 0);
  addEventListener('storage', (e) => { if (e.key === SEEN && B && B.mode === 'saver') wake(); });
  const activity = (e) => {
    last = Date.now();
    if (last - told > 5000) { told = last; try { localStorage.setItem(SEEN, last); } catch { /* storage full: this window alone */ } }
    if (!B) return;
    if (B.mode === 'saver') {
      /* The key that wakes the screen does nothing else. */
      if (e.type === 'keydown' && !B.waking) { e.preventDefault(); e.stopImmediatePropagation(); }
      wake();
    } else if (e.type === 'keydown' && !e.metaKey && !e.ctrlKey && !e.altKey) {
      /* The board has the keyboard: nothing typed reaches the app beneath it. */
      key(e);
      e.preventDefault(); e.stopImmediatePropagation();
    }
  };
  for (const t of ['keydown', 'pointermove', 'pointerdown', 'wheel', 'touchstart']) addEventListener(t, activity, { capture: true, passive: false });
  /* The browser pane is not this page: the desktop app says when the owner is at work in it. */
  const desk = window.swimDesktop;
  if (desk && desk.browser && desk.browser.onActive) desk.browser.onActive(() => activity({ type: 'pane' }));
  addEventListener('resize', () => { if (B) fit(); });
  document.addEventListener('dblclick', (e) => { if (e.target.closest('[data-logo]')) { getSelection().removeAllRanges(); open('edit'); } });
  setInterval(() => {
    if (!B && !document.hidden && !calm.matches && Date.now() - seen() > IDLE) open('saver');
  }, 5000);

  /* The screensaver is up: the owner is away. */
  const on = () => !!B && B.mode === 'saver';
  return { open, close, on };
})();
