/* Annotate's picker, what runs in a page while the owner points at a part of it: the part under the pointer is outlined,
   a click picks it (and does nothing else to the page), Escape gives up. Answers what was picked, described as an agent
   can use it (a unique selector, its parents, tag, attributes, text, HTML, the component that drew it, styles, box), or null.
   The outline stays until `window.__swimPick.clear()`, for the picture.

   One file for the two places it runs: the desktop window's browser pane (desktop/annotate.js, which requires it and sends
   `pick` to the page as text) and an HTML page in the projector, which the server gives it with framepick.js
   (projector.with_find). Sent as text, `pick` gets nothing from Swim: it must stay whole on its own. */
'use strict';

function pick() {
  return new Promise((done) => {
    if (window.__swimPick) window.__swimPick.stop(null);
    const host = document.createElement('swim-annotate');
    host.style.cssText = 'all:initial;position:fixed;inset:0;pointer-events:none;z-index:2147483647';
    const root = host.attachShadow({ mode: 'closed' });
    root.innerHTML = '<style>*{pointer-events:none}.box{position:fixed;box-sizing:border-box;border:2px solid #d4ef00;background:rgba(212,239,0,.14);border-radius:3px;display:none}'
      + '.tag{position:fixed;font:500 12px/1.5 -apple-system,system-ui,sans-serif;background:#111;color:#e8ff4d;padding:2px 7px;border-radius:5px;white-space:nowrap;display:none}</style>'
      + '<div class="box"></div><div class="tag"></div>';
    document.documentElement.appendChild(host);
    const box = root.querySelector('.box'), tag = root.querySelector('.tag');
    let el = null;
    const short = (n) => n.localName + (n.id ? '#' + n.id : '') + [...n.classList].slice(0, 2).map((c) => '.' + c).join('');
    const draw = () => {
      if (!el || !el.isConnected) { box.style.display = tag.style.display = 'none'; return; }
      const r = el.getBoundingClientRect();
      Object.assign(box.style, { display: 'block', left: r.left + 'px', top: r.top + 'px', width: r.width + 'px', height: r.height + 'px' });
      tag.textContent = short(el) + '  ' + Math.round(r.width) + '×' + Math.round(r.height);
      Object.assign(tag.style, { display: 'block', left: Math.max(2, Math.min(r.left, innerWidth - 240)) + 'px', top: (r.top > 26 ? r.top - 24 : Math.min(r.bottom + 4, innerHeight - 24)) + 'px' });
    };
    const at = (e) => { const n = document.elementFromPoint(e.clientX, e.clientY); return n && n !== host ? n : null; };
    const move = (e) => { const n = at(e); if (n !== el) { el = n; draw(); } };
    const block = (e) => { e.preventDefault(); e.stopImmediatePropagation(); };
    const click = (e) => { block(e); const n = at(e) || el; if (n) { el = n; draw(); stop(describe(n)); } };
    const key = (e) => { if (e.key === 'Escape') { block(e); stop(null); } };
    const on = (add) => {
      const f = (add ? addEventListener : removeEventListener).bind(window);
      f('mousemove', move, true); f('click', click, true); f('keydown', key, true); f('scroll', draw, true); f('resize', draw, true);
      for (const t of ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'dblclick', 'contextmenu', 'auxclick']) f(t, block, true);
    };
    function stop(found) {
      on(false);
      if (!found) host.remove();
      window.__swimPick = found ? { stop: () => host.remove(), clear: () => { host.remove(); delete window.__swimPick; } } : undefined;
      done(found);
    }
    window.__swimPick = { stop, clear: () => host.remove() };
    on(true);

    function unique(s) { try { return document.querySelectorAll(s).length === 1; } catch { return false; } }
    function selector(n) {
      const parts = [];
      for (; n && n.nodeType === 1 && n !== document.documentElement; n = n.parentElement) {
        const test = n.getAttribute('data-testid') || n.getAttribute('data-test');
        if (n.id && unique('#' + CSS.escape(n.id))) { parts.unshift('#' + CSS.escape(n.id)); break; }
        if (test && unique('[data-testid="' + test + '"]')) { parts.unshift('[data-testid="' + test + '"]'); break; }
        let s = n.localName;
        const cls = [...n.classList].filter((c) => /^[a-zA-Z_-][\w-]*$/.test(c) && c.length < 40).slice(0, 2);
        if (cls.length) s += '.' + cls.map((c) => CSS.escape(c)).join('.');
        const p = n.parentElement;
        if (p) { const same = [...p.children].filter((c) => c.localName === n.localName); if (same.length > 1) s += ':nth-of-type(' + (same.indexOf(n) + 1) + ')'; }
        parts.unshift(s);
        if (unique(parts.join(' > '))) break;
      }
      return parts.join(' > ');
    }
    function components(n) {   /* who drew it, in a development build: the nearest first */
      const out = [];
      const fiberKey = Object.keys(n).find((k) => k.startsWith('__reactFiber$') || k.startsWith('__reactInternalInstance$'));
      for (let f = fiberKey && n[fiberKey]; f && out.length < 4; f = f.return) {
        const t = f.type;
        if (typeof t === 'function' || (t && typeof t === 'object')) {
          const name = t.displayName || t.name || (t.render && (t.render.displayName || t.render.name));
          const src = f._debugSource;
          if (name) out.push({ framework: 'react', name, file: src ? src.fileName + ':' + src.lineNumber : '' });
        }
      }
      for (let c = n.__vueParentComponent; c && out.length < 4; c = c.parent) {
        const t = c.type || {};
        out.push({ framework: 'vue', name: t.__name || t.name || '', file: t.__file || '' });
      }
      for (let m = n; m && out.length < 4; m = m.parentElement) {
        if (m.__svelte_meta && m.__svelte_meta.loc) { const l = m.__svelte_meta.loc; out.push({ framework: 'svelte', name: '', file: l.file + ':' + l.line }); break; }
      }
      return out;
    }
    function describe(n) {
      const r = n.getBoundingClientRect(), cs = getComputedStyle(n), attrs = {};
      for (const a of n.attributes) if (!/^on/i.test(a.name) && a.name !== 'style') attrs[a.name] = a.value.slice(0, 200);
      let html = n.outerHTML;
      if (html.length > 1500) html = html.slice(0, 1500) + '…';
      const path = [];
      for (let p = n.parentElement; p && p !== document.body && path.length < 5; p = p.parentElement) path.unshift(short(p));
      const styles = {};
      for (const k of ['display', 'position', 'color', 'background-color', 'font-family', 'font-size', 'font-weight', 'line-height', 'margin', 'padding', 'border', 'border-radius', 'width', 'height', 'opacity', 'z-index'])
        styles[k] = cs.getPropertyValue(k);
      let fwd = [];
      try { fwd = components(n); } catch { /* the page's own objects: nothing to say */ }
      return {
        url: location.href, title: document.title, selector: selector(n), path: path.join(' > '), tag: n.localName, attrs,
        text: String(n.innerText || n.value || n.getAttribute('aria-label') || n.getAttribute('alt') || '').replace(/\s+/g, ' ').trim().slice(0, 300),
        html, styles, components: fwd,
        rect: { x: Math.round(r.left), y: Math.round(r.top), width: Math.round(r.width), height: Math.round(r.height) },
        viewport: { width: innerWidth, height: innerHeight }, scroll: { x: Math.round(scrollX), y: Math.round(scrollY) }, dpr: devicePixelRatio,
      };
    }
  });
}

/* The part of the viewport the picture takes: the part with some room around it, at least 480×280 when the page has it,
   at most the viewport. In the page's pixels. */
function crop(rect, viewport, pad = 48, min = { width: 480, height: 280 }) {
  const fit = (start, size, room, least) => {
    let a = Math.max(0, start - pad), b = Math.min(room, start + size + pad);
    if (b - a < least) { const grow = least - (b - a); a = Math.max(0, a - grow / 2); b = Math.min(room, a + least); a = Math.max(0, b - least); }
    return [Math.floor(a), Math.ceil(b)];
  };
  const [x0, x1] = fit(rect.x, rect.width, viewport.width, Math.min(min.width, viewport.width));
  const [y0, y1] = fit(rect.y, rect.height, viewport.height, Math.min(min.height, viewport.height));
  return { x: x0, y: y0, width: Math.max(1, x1 - x0), height: Math.max(1, y1 - y0) };
}

module.exports = { pick, crop };
