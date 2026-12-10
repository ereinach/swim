'use strict';
/* The sources a reply drew on (`sources` on the message, swim/consulted.py): one line per category, Swim's own first,
   then what is outside it. A click on a line opens its whole list; each source says whether the agent read it (a filled
   mark) or only met it, in a search's results or named in the reply (a hollow one). A click on one opens it: a pointer in
   the source sheet (sources.js), a page in the browser, a thread. Replies written before it keep their old lines. */
const SOURCE_CATS = {
  knowledge: ['Knowledge', 1], history: ['History', 1], threads: ['Threads', 1], backlog: ['Backlog', 1],
  calendar: ['Calendar', 1], people: ['People', 1], mail: ['Mail', 1], calls: ['Calls', 1], attachments: ['Attachments', 1],
  skills: ['Skills', 1], web: ['Web', 0], resources: ['Apps and databases', 0], files: ['Files', 0],
};
const srcOpen = new Set();
const srcMark = (read) => `<span class="srcmark ${read ? 'read' : ''}" role="img" aria-label="${read ? 'Read' : 'Not read'}" title="${read ? 'Read' : 'Not read: met in a search, or named in the reply'}"></span>`;
function srcItem(x) {
  const t = esc(x.title);
  const link = x.ref ? `<a href="#" data-cite="${esc(x.ref)}" title="Read it">${t}</a>`
    : x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener" title="${esc(x.url)}">${t}</a>`
    : x.thread ? `<a href="${base()}/t/${esc(x.thread)}" title="Open the thread">${t}</a>`
    : x.skill ? `<a href="#" data-skill="${esc(x.skill)}" title="Read this skill">${t}</a>`
    : `<span title="${esc(x.path || '')}">${t}</span>`;
  return `<li>${srcMark(x.read)}${link}</li>`;
}
function consultedBlock(m) {
  if (!m.sources) return recalled(m) + skillsUsed(m);
  const all = [...m.sources, ...(m.skills || []).map((s) => ({ cat: 'skills', title: s.name, read: true, skill: s.path }))];
  const lines = Object.entries(SOURCE_CATS).map(([cat, [label, inner]]) => {
    const xs = all.filter((x) => x.cat === cat);
    if (!xs.length) return '';
    xs.sort((a, b) => b.read - a.read);
    const read = xs.filter((x) => x.read).length, key = `${m.time}|${cat}`;
    const count = read === xs.length ? `${read}` : `${read} read · ${xs.length - read} not`;
    return `<details class="srccat ${inner ? 'inner' : 'outer'}" data-src-open="${esc(key)}" ${srcOpen.has(key) ? 'open' : ''}>
      <summary><span class="srclabel">${esc(label)}</span><span class="srccount">${count}</span><span class="srcpeek">${xs.slice(0, 3).map((x) => esc(x.title)).join(', ')}</span></summary>
      <ul>${xs.map(srcItem).join('')}</ul></details>`;
  }).filter(Boolean);
  return lines.length ? `<div class="consulted cond" aria-label="Sources">${lines.join('')}</div>` : '';
}
document.addEventListener('toggle', (e) => {
  const d = e.target;
  if (!d.dataset || !d.dataset.srcOpen) return;
  d.open ? srcOpen.add(d.dataset.srcOpen) : srcOpen.delete(d.dataset.srcOpen);
}, true);
