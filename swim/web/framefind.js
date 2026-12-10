/* Find inside an HTML page shown in the projector. The page runs in a sandbox Swim cannot reach into, so the
   server adds this script to it (routes/threads.py, projection): Swim's find bar (find.js) sends the words by
   postMessage, the matches are painted here with the CSS Custom Highlight API, and the count goes back.
   Cmd+F and Cmd+G pressed in the page open the bar and step through it. Nothing of the page is changed. */
(() => {
  if (window.parent === window) return;
  const F = { q: '', hits: [], at: -1 };
  const tell = (m) => parent.postMessage({ swimFrame: m }, '*');
  const style = document.createElement('style');
  style.textContent = '::highlight(swim-find){background-color:rgba(255,200,0,.35)}::highlight(swim-find-now){background-color:#ff9632;color:#000}';
  const collect = (q) => {
    const hits = [], needle = q.toLowerCase();
    const nodes = [];
    let text = '';
    const walk = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      const p = n.parentElement;
      if (!n.length || !p || p.closest('script, style, noscript, template') || !p.checkVisibility()) continue;
      nodes.push({ node: n, start: text.length });
      text += n.data;
    }
    const at = (off, end) => {
      for (const x of nodes) if (off < x.start + x.node.length + (end ? 1 : 0)) return [x.node, off - x.start];
      const l = nodes[nodes.length - 1]; return [l.node, l.node.length];
    };
    const low = text.toLowerCase();
    for (let i = low.indexOf(needle); i >= 0 && needle; i = low.indexOf(needle, i + needle.length)) {
      const r = document.createRange(), [a, ao] = at(i, false), [b, bo] = at(i + needle.length, true);
      r.setStart(a, ao); r.setEnd(b, bo);
      hits.push(r);
    }
    return hits;
  };
  const paint = () => {
    if (!CSS.highlights) return;
    if (!style.isConnected) (document.head || document.documentElement).append(style);
    CSS.highlights.set('swim-find', new Highlight(...F.hits));
    CSS.highlights.set('swim-find-now', F.hits[F.at] ? new Highlight(F.hits[F.at]) : new Highlight());
  };
  const show = () => {
    const r = F.hits[F.at];
    if (!r) return;
    const b = r.getBoundingClientRect();
    if (b.top < 40 || b.bottom > innerHeight) r.startContainer.parentElement.scrollIntoView({ block: 'center', inline: 'nearest' });
  };
  const report = () => tell({ found: { active: F.hits.length ? F.at + 1 : 0, matches: F.hits.length } });
  addEventListener('message', (e) => {
    const m = e.source === parent && e.data && e.data.swimFind;
    if (!m) return;
    if (m.stop) { F.q = ''; F.hits = []; F.at = -1; CSS.highlights?.delete('swim-find'); CSS.highlights?.delete('swim-find-now'); return; }
    if (m.q !== F.q || m.fresh) {   /* new words: from the first match on screen or below it */
      F.q = m.q; F.hits = F.q ? collect(F.q) : [];
      const i = F.hits.findIndex((r) => r.getBoundingClientRect().bottom >= 0);
      F.at = F.hits.length ? (i < 0 ? 0 : i) : -1;
    } else if (F.hits.length) F.at = (F.at + (m.forward === false ? -1 : 1) + F.hits.length) % F.hits.length;
    paint(); show(); report();
  });
  addEventListener('keydown', (e) => {
    const mac = /Mac/.test(navigator.platform), cmd = mac ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey;
    if (!cmd || e.altKey || (e.code !== 'KeyF' && e.code !== 'KeyG')) return;
    if (e.code === 'KeyF' && e.shiftKey) return;
    e.preventDefault();
    tell(e.code === 'KeyF' ? { key: 'find' } : { key: e.shiftKey ? 'prev' : 'next' });
  }, true);
})();
