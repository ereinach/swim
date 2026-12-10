/* Surfaces: an interface an agent drew in its reply as A2UI (a2ui.org), which the owner fills in and answers.

   The server compiled and checked what the agent wrote (surfaces.py) and kept the protocol's messages on the message
   (`m.surfaces`). They are drawn by A2UI's own renderer, vendor/a2ui.js (built by web-build/), loaded when the first
   surface shows. A thread is drawn as HTML text, and a surface is a live element: its card is left empty and filled
   here as soon as it is in the page, with the same element each time, so what the owner typed stays through a redraw.
   A button's action goes back to the agent as a message, as with the other blocks; a surface that is no longer the last
   word still shows, and answers nothing (`inert`). Its colours are the page's (a2ui.css).

   Two of Swim's own blocks are drawn as surfaces too, `questions` and `compare`: the agent writes them as before
   (blocks.py, cards.py: a few lines each), and `SURFACE_OF` makes each one's A2UI messages here, when it is drawn, and
   says what its actions mean. Another block moves to A2UI by getting an entry there. */
const SURF = {};   /* "thread:message:kind" -> { el: its <a2ui-surface>, p: its processor }, once drawn; kind is the place
                      of a surface the agent drew (0, 1…) or the name of a block of SURFACE_OF */
let a2uiLoading = null;
function a2uiReady() {
  return a2uiLoading || (a2uiLoading = new Promise((ok, no) => {
    const s = document.createElement('script');
    s.src = '/vendor/a2ui.js';
    s.onload = () => { A2UI.setMarkdownRenderer(async (text) => surfaceMd(text)); ok(); };
    s.onerror = () => { a2uiLoading = null; s.remove(); no(new Error('The A2UI renderer did not load.')); };
    document.head.append(s);
  }));
}

/* The card of a surface: a slot A2UI's renderer fills (surfaceFill), with what Swim shows around it. */
function surfaceSlot(t, m, kind, i, { on = live(t, i), cls = '', before = '', after = '' } = {}) {
  const key = bkey(t, m);
  return `<div class="block surface ${cls} ${on ? '' : 'past'}" data-block="${esc(key)}" style="color-scheme:${S.dark ? 'dark' : 'light'}" ${on ? '' : 'inert'}>${before}<div class="slot" data-surface="${esc(key)}:${esc(kind)}"></div>${after}</div>`;
}
function surfaceCard(t, m, s, k, i) {
  if (s.error) {
    return `<div class="block surface bad" data-block="${esc(bkey(t, m))}"><div class="mu">A surface ${esc(m.who)} drew could not be shown</div>
      <div>${esc(s.error)}</div><details><summary>What was written</summary><pre>${esc(s.source || '')}</pre></details></div>`;
  }
  return surfaceSlot(t, m, k, i);
}

/* The messages as this renderer reads them. v1.0 writes a component's own keys with an `@` (`@checks`, `@accessibility`,
   `@metadata`, `@catalogId`), and so does the SDK that compiled them; the renderer's basic catalog (0.15.0) still reads
   them bare and refuses the others. What is kept on the message is the protocol's: only the copy drawn is changed.
   Delete this once a renderer reads them (an upgrade that breaks tests/desktop/web-surfaces.test.js says when). */
const SURFACE_KEYS = ['@checks', '@accessibility', '@metadata', '@catalogId'];
function surfaceWire(messages) {
  const bare = (c) => Object.fromEntries(Object.entries(c).map(([k, v]) => [SURFACE_KEYS.includes(k) && !(k.slice(1) in c) ? k.slice(1) : k, v]));
  return messages.map((m) => {
    const key = m.createSurface ? 'createSurface' : m.updateComponents ? 'updateComponents' : '', list = key && m[key].components;
    return Array.isArray(list) ? { ...m, [key]: { ...m[key], components: list.map(bare) } } : m;
  });
}

/* a Text's markdown, drawn as a reply's; one plain line (a label, a button's word) stays a line, not a paragraph */
function surfaceMd(text) {
  const h = md(String(text ?? '')).trim(), one = h.match(/^<p>([\s\S]*)<\/p>$/);
  return one && !one[1].includes('<p>') ? one[1] : h;
}

/* what the owner's click says to the agent: the action's own words or its name, then each value it carries */
function surfaceText(a) {
  const val = (v) => (typeof v === 'string' ? v : JSON.stringify(v));
  const ctx = Object.entries(a.context || {}).map(([k, v]) => `- ${k}: ${val(v)}`);
  return [typeof a.userMessage === 'string' && a.userMessage.trim(), `\`${a.name}\`${ctx.length ? ':' : ''}`, ...ctx].filter(Boolean).join('\n');
}

/* which message and which surface a key names */
function surfaceOf(key) {
  const at = key.lastIndexOf(':'), kind = key.slice(at + 1), t = S.thread;
  const m = t && t.messages.find((x) => bkey(t, x) === key.slice(0, at));
  return { t, m, kind, of: SURFACE_OF[kind] };
}

function surfaceSaid(key, a) {
  const slot = document.querySelector(`[data-surface="${CSS.escape(key)}"]`), host = slot && slot.closest('.block');
  if (!host || host.inert || host.dataset.sent || !a || !a.name) return;
  const { t, m, of } = surfaceOf(key);
  if (!m) return;
  const text = of ? of.said(t, m, a, key) : surfaceText(a);
  if (!text) return;   /* an action of Swim's own (a sort), or nothing to send yet */
  host.dataset.sent = '1';
  host.inert = true;
  guard(() => answer(text, slot));
}

async function surfaceFill(slot) {
  const key = slot.dataset.surface;
  if (!SURF[key]) {
    const { t, m, kind, of } = surfaceOf(key), s = m && !of && (m.surfaces || [])[+kind];
    if (!m || !(of || (s && s.messages))) return;
    slot.dataset.filling = '1';
    try {
      await a2uiReady();
      if (!SURF[key]) {
        const made = [], p = new A2UI.MessageProcessor([A2UI.basicCatalog], (a) => surfaceSaid(key, a));
        p.onSurfaceCreated((x) => made.push(x));
        p.processMessages(of ? of.messages(t, m, key) : surfaceWire(s.messages));
        if (!made.length) throw new Error('It holds no surface.');
        const el = Object.assign(document.createElement('a2ui-surface'), { surface: made[0] });
        SURF[key] = { p, el };
        if (of && of.watch) ['input', 'change', 'click'].forEach((e) => el.addEventListener(e, () => requestAnimationFrame(() => of.watch(t, m, key))));
      }
    } catch (e) {
      slot.closest('.block').classList.add('bad');
      slot.textContent = `This surface could not be drawn. ${e.message || e}`;
      return;
    } finally { delete slot.dataset.filling; }
  }
  if (slot.isConnected && !slot.firstChild) slot.append(SURF[key].el);
}

/* ------------------------------------------------- Swim's blocks, as surfaces */
/* One surface of the basic catalog, whole: its components (one of them `root`) and its data. */
const surfaceMade = (components, dataModel) => [{ version: '1.0', createSurface: { surfaceId: 'main', catalogId: A2UI.basicCatalog.id, components, dataModel } }];
const surfaceBound = (path) => ({ '@path': path });
const SORTS = {};   /* each comparison's sort: { col, down } */
const CHOSE = 'I choose **';
/* a comparison's rows as its surface holds them, sorted as the owner asked, and its headings with the arrow */
function compareData(c, sort) {
  let rows = c.rows.map((row) => ({ name: row.cells[0], ...Object.fromEntries(row.cells.map((x, n) => [`c${n}`, n ? x : x + (row.recommended ? ' (recommended)' : '')])), cells: row.cells }));
  if (sort) {
    const at = (r) => r.cells[sort.col] ?? '', nums = rows.every((r) => at(r) === '' || chartNum(at(r)) !== null);
    rows.sort((a, b) => (nums ? (chartNum(at(a)) ?? 0) - (chartNum(at(b)) ?? 0) : at(a).localeCompare(at(b))) * (sort.down ? -1 : 1));
  }
  return { rows: rows.map(({ cells, ...r }) => r), head: c.head.map((h, n) => h + (sort && sort.col === n ? (sort.down ? ' ↓' : ' ↑') : '')) };
}
/* A question's answer: what was picked, then what was typed; a call's word left as it was heard is no answer. */
function questionAnswer(t, q, picked, typed) {
  typed = String(typed ?? '').trim();
  const seed = (callWord(t, q) || {}).guess || '';
  const picks = [].concat(picked || []).map((v) => (q.options[+v] || {}).label).filter(Boolean);
  return seed ? (typed && typed !== seed ? [typed] : picks) : [...picks, ...(typed ? [typed] : [])];
}
/* the button's word and each tab's title, from the answers so far and the tab on screen */
function questionsLook(t, m, data, at) {
  const qs = m.questions, picked = data.picked || {}, typed = data.typed || {};
  const done = qs.map((q, n) => questionAnswer(t, q, picked[`q${n}`], typed[`q${n}`]).length > 0);
  const word = qs.length === 1 ? 'Send answer' : at < qs.length - 1 ? (done[at] ? 'Next' : 'Skip') : 'Send answers';
  return { word, titles: qs.map((_, n) => `Question ${n + 1}${done[n] ? ' ✓' : ''}`) };
}
/* the tabs of a questions surface, as drawn: the renderer keeps the one on screen in `activeIndex` */
const questionsTabs = (key) => (SURF[key] && SURF[key].el.querySelector ? SURF[key].el.querySelector('a2ui-tabs') : null);
const SURFACE_OF = {
  /* `questions`: each with its options to pick from and a field for another answer, in tabs when there are several.
     The one button goes through them: Skip while the question on screen is not answered, Next once it is, and on the
     last one Send answers, which sends them all; a tab answered shows a ✓ (`watch`, after each input or click).
     A question about a word of a call starts with that word in its field (calls.js). */
  questions: {
    messages(t, m) {
      const qs = m.questions, parts = [], data = { picked: {}, typed: {} }, context = {};
      const tabs = qs.map((q, n) => {
        const word = callWord(t, q), kids = [`q${n}_asks`];
        parts.push({ id: `q${n}_asks`, component: 'Text', text: q.q });
        if (q.options.length) {
          kids.push(`q${n}_pick`);
          parts.push({ id: `q${n}_pick`, component: 'ChoicePicker', variant: q.many ? 'multipleSelection' : 'mutuallyExclusive', value: surfaceBound(`/picked/q${n}`),
            options: q.options.map((o, k) => ({ value: String(k), label: o.label + (o.recommended ? ' (recommended)' : '') + (o.note ? `: ${o.note}` : '') })) });
        }
        kids.push(`q${n}_other`);
        parts.push({ id: `q${n}_other`, component: 'TextField', label: word ? 'What was said' : q.options.length ? 'Something else' : 'Your answer', value: surfaceBound(`/typed/q${n}`) },
          { id: `q${n}`, component: 'Column', children: kids });
        data.picked[`q${n}`] = [];
        data.typed[`q${n}`] = word ? word.guess : '';
        context[`picked${n}`] = surfaceBound(`/picked/q${n}`);
        context[`typed${n}`] = surfaceBound(`/typed/q${n}`);
        return { title: surfaceBound(`/titles/${n}`), child: `q${n}` };
      });
      Object.assign(data, questionsLook(t, m, data, 0));
      if (qs.length > 1) parts.push({ id: 'all', component: 'Tabs', tabs });
      parts.push({ id: 'send_word', component: 'Text', text: surfaceBound('/word') },
        { id: 'send', component: 'Button', variant: 'primary', child: 'send_word', action: { event: { name: 'answer', context } } },
        { id: 'root', component: 'Column', children: [qs.length > 1 ? 'all' : 'q0', 'send'] });
      return surfaceMade(parts, data);
    },
    /* each question with its answer in bold, as the agents have always read them; nothing is sent while nothing is answered.
       Before the last tab, the button moves to the next one and sends nothing. */
    said(t, m, a, key) {
      const tabs = key && questionsTabs(key);
      if (tabs && tabs.activeIndex < m.questions.length - 1) {
        tabs.activeIndex += 1;
        SURFACE_OF.questions.watch(t, m, key);
        return '';
      }
      const c = a.context || {};
      const answers = m.questions.map((q, n) => questionAnswer(t, q, c[`picked${n}`], c[`typed${n}`]));
      return answers.some((x) => x.length) ? m.questions.map((q, n) => `- ${q.q} **${answers[n].join(', ') || 'No answer'}**`).join('\n') : '';
    },
    /* the button's word and the tabs' titles, as the owner answers and moves */
    watch(t, m, key) {
      const s = SURF[key], tabs = questionsTabs(key);
      if (!s || !s.el.surface) return;
      const data = s.el.surface.dataModel.get('/') || {}, look = questionsLook(t, m, data, tabs ? tabs.activeIndex : 0);
      const ups = ['word', 'titles'].filter((k) => JSON.stringify(look[k]) !== JSON.stringify(data[k]));
      if (ups.length) s.p.processMessages(ups.map((k) => ({ version: '1.0', updateDataModel: { surfaceId: 'main', path: `/${k}`, value: look[k] } })));
    },
  },
  /* `compare`: a table made of rows, one per option from the surface's data, each with its Choose; a heading is a button
     that sorts by its column, which changes the data and is sent to nobody. */
  compare: {
    messages(t, m, key) {
      const c = m.compare, parts = [], wide = (n) => (n ? 2 : 3);
      c.head.forEach((_, n) => parts.push({ id: `h${n}_word`, component: 'Text', text: surfaceBound(`/head/${n}`), variant: 'caption' },
        { id: `h${n}`, component: 'Button', variant: 'borderless', child: `h${n}_word`, weight: wide(n), action: { event: { name: 'sort', context: { col: n } } } },
        { id: `c${n}`, component: 'Text', text: surfaceBound(`c${n}`), weight: wide(n) }));
      parts.push({ id: 'pick_word', component: 'Text', text: 'Choose' },
        { id: 'pick', component: 'Button', child: 'pick_word', action: { event: { name: 'choose', context: { name: surfaceBound('name') } } } },
        { id: 'head', component: 'Row', align: 'center', children: c.head.map((_, n) => `h${n}`) },   /* a2ui.css leaves the room of the Choose buttons */
        { id: 'row', component: 'Row', align: 'center', children: [...c.head.map((_, n) => `c${n}`), 'pick'] },
        { id: 'rows', component: 'List', direction: 'vertical', children: { path: '/rows', componentId: 'row' } },
        { id: 'title', component: 'Text', text: c.title || 'Compare', variant: 'caption' },
        { id: 'root', component: 'Column', children: ['title', 'head', 'rows'] });
      return surfaceMade(parts, compareData(c, SORTS[key]));
    },
    said(t, m, a, key) {
      const c = m.compare, x = a.context || {};
      if (a.name === 'choose') return x.name ? `${CHOSE}${x.name}**${c.title ? ` (${c.title})` : ''}.` : '';
      const col = +x.col, was = SORTS[key], data = compareData(c, SORTS[key] = { col, down: !!(was && was.col === col && !was.down) });
      SURF[key].p.processMessages(['rows', 'head'].map((k) => ({ version: '1.0', updateDataModel: { surfaceId: 'main', path: `/${k}`, value: data[k] } })));
      return '';
    },
  },
};

/* a reply being written: its surface is not shown as the text it is made of */
const surfaceDraft = (text) => String(text || '').replace(/^[ \t]*(?:```[\w-]*[ \t]*\n[ \t]*)?<a2ui>[\s\S]*?(?:<\/a2ui>[ \t]*(?:\n[ \t]*```)?|$(?![\s\S]))/gm, '\n*Drawing a surface…*\n');

new MutationObserver(() => {
  document.querySelectorAll('[data-surface]:empty:not([data-filling])').forEach(surfaceFill);
}).observe(document.documentElement, { childList: true, subtree: true });
