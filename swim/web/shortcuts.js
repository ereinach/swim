'use strict';

/* ------------------------------------------------------------- shortcuts
   Three layers, one look everywhere:
   - cmd+shift+key drives the general interface (tabs, Settings, mode, rail);
   - option+key cycles through systems (option+digit picks a workspace,
     option+up/down cycles workspaces, option+left/right cycles tabs);
   - ctrl+key acts on items of the panel on screen; each panel has its own.
   A button joins a layer with data-layer="cmd|opt|ctrl" and data-key="a".
   Holding the modifiers shows its key in brackets, [a]dmin; hovering shows
   the whole shortcut, cmd+shift+[a]dmin. Optional: data-label (tooltip text
   when it differs from the visible text) and data-at (index of the key letter). */
const MAC = /Mac|iPhone|iPad/.test(navigator.platform);
const LAYER = { cmd: MAC ? 'cmd+shift' : 'ctrl+shift', opt: MAC ? 'option' : 'alt', ctrl: 'ctrl' };
/* ctrl+these are Mac text-editing keys (start of line, delete forward...):
   inside a text field they stay with the field. */
const EDITING = new Set('abdefhklnoptvy');
/* how a key that is no letter is written in a hint */
const KEYNAME = { Backspace: '⌫' };
function layerOf(e) {
  const cmd = MAC ? e.metaKey : e.ctrlKey;
  if (cmd && e.shiftKey && !e.altKey && (MAC ? !e.ctrlKey : !e.metaKey)) return 'cmd';
  if (e.altKey && !e.metaKey && !e.ctrlKey && !e.shiftKey) return 'opt';
  if (e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey) return 'ctrl';
  return '';
}
function keyAt(el) {
  const label = el.dataset.label || el.textContent.trim() || el.getAttribute('aria-label') || '';
  const k = el.dataset.key;
  const at = el.dataset.at !== undefined ? +el.dataset.at : label.toLowerCase().indexOf(k);
  return { label, at };
}
function decorate(root) {
  root.querySelectorAll('[data-key]').forEach((el) => {
    if (el.querySelector('.kc')) return;
    const k = el.dataset.key;
    const text = el.textContent;   /* data-at counts from the first visible character */
    let at = el.dataset.at !== undefined ? +el.dataset.at + text.length - text.trimStart().length : -1, seen = 0;
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      const i = at >= 0 ? (at - seen < n.length ? at - seen : -1) : n.data.toLowerCase().indexOf(k);
      seen += n.length;
      if (i < 0) continue;
      const span = document.createElement('span');
      span.className = 'kc';
      const rest = n.splitText(i);
      rest.splitText(1);
      rest.replaceWith(span);
      span.append(rest);
      el.classList.remove('kbadge');
      return;
    }
    el.classList.add('kbadge');   /* no visible letter, an icon: the hint is a badge */
  });
}
new MutationObserver(() => decorate(document.body)).observe(document.body, { childList: true, subtree: true });

/* Holding: the hints appear after a short hold, so a quick shortcut does not flash them. */
let holdTimer = 0, held = '';
function hold(e) {
  const layer = layerOf(e);
  if (layer === held) return;
  clearTimeout(holdTimer); holdTimer = 0;
  document.body.classList.remove('hold-cmd', 'hold-opt', 'hold-ctrl');
  held = layer;
  if (layer) holdTimer = setTimeout(() => { holdTimer = 0; document.body.classList.add('hold-' + layer); }, 150);
}
const release = () => hold({});
window.addEventListener('keyup', hold);
window.addEventListener('blur', release);
document.addEventListener('visibilitychange', release);
document.addEventListener('mousemove', (e) => { if (held !== layerOf(e)) hold(e); });

/* Hover: a small tooltip with the whole shortcut. */
const tip = document.createElement('div');
tip.id = 'tip'; tip.setAttribute('role', 'tooltip');
document.body.append(tip);
let tipTimer = 0;
function hideTip() { clearTimeout(tipTimer); tip.classList.remove('show'); }
document.addEventListener('mouseover', (e) => {
  const el = e.target.closest('[data-key]');
  if (!el) return hideTip();
  if (el === tip.owner && tip.classList.contains('show')) return;
  hideTip();
  tip.owner = el;
  tipTimer = setTimeout(() => {
    const { label, at } = keyAt(el);
    const k = esc(KEYNAME[el.dataset.key] || el.dataset.key);
    tip.innerHTML = `<span class="mods">${LAYER[el.dataset.layer]}+</span>` + (at >= 0
      ? `${esc(label.slice(0, at))}<b>[${k}]</b>${esc(label.slice(at + 1))}`
      : `<b>[${k}]</b> ${esc(label)}`);
    const r = el.getBoundingClientRect();
    tip.classList.add('show');
    const w = tip.offsetWidth;
    tip.style.left = Math.max(8, Math.min(r.left + r.width / 2 - w / 2, innerWidth - w - 8)) + 'px';
    tip.style.top = (r.bottom + 8 + tip.offsetHeight > innerHeight ? r.top - tip.offsetHeight - 8 : r.bottom + 8) + 'px';
  }, 450);
});
document.addEventListener('mousedown', hideTip);
window.addEventListener('scroll', hideTip, true);

/* Pressing. */
const visible = (el) => el.offsetParent !== null || el.getClientRects().length > 0;
const inField = () => { const a = document.activeElement; return !!a && (a.isContentEditable || a.matches('input, textarea, select')); };
const inTerm = () => { const a = document.activeElement; return !!a && !!a.closest('.xterm'); };
function cycle(list, cur, step) {
  const i = list.indexOf(cur);
  return list[i < 0 ? (step > 0 ? 0 : list.length - 1) : (i + step + list.length) % list.length];
}
window.addEventListener('keydown', (e) => {
  hold(e);
  hideTip();
  if ((MAC ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey) && !e.shiftKey && !e.altKey && e.code === 'KeyT') {   /* cmd+T: the browser, beside the page */
    e.preventDefault();
    if (!e.repeat) newTab();
    return;
  }
  const plain = (MAC ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey) && !e.altKey;
  if (plain && !e.isComposing && !(inTerm() && !MAC) && ['KeyN', 'KeyM', 'KeyP'].includes(e.code) && !(e.shiftKey && e.code !== 'KeyP')) {
    e.preventDefault();   /* cmd+N a thread, cmd+M an email, cmd+P the projector, cmd+shift+P a browser tab in it */
    if (e.repeat) return;
    if (e.code === 'KeyN') go(`${base()}/new`);
    else if (e.code === 'KeyM') newMail();
    else if (e.shiftKey) newTab();
    else toggleProjector();
    return;
  }
  const layer = layerOf(e);
  if (layer === 'cmd' && e.code === 'KeyA' && S.route.page === 'thread' && $('#archive') && !e.isComposing) {   /* cmd+shift+A: archive the thread on screen */
    e.preventDefault();
    if (!e.repeat) $('#archive').click();
    return;
  }
  if (!layer || e.isComposing) return;
  if (layer !== 'cmd' && inTerm()) return;   /* option and ctrl belong to the terminal while it has the keyboard */
  const k = e.code.startsWith('Key') ? e.code.slice(3).toLowerCase() : e.code.startsWith('Digit') ? e.code.slice(5) : e.code;
  if (layer === 'opt' && k.startsWith('Arrow')) {
    if (inField()) return;   /* option+arrows move by word and paragraph in text */
    e.preventDefault();
    const admin = S.route.page === 'admin';
    if (k === 'ArrowUp' || k === 'ArrowDown') {
      const ids = S.workspaces.map((w) => w.id);
      go(`#/w/${cycle(ids, admin ? null : S.route.wid, k === 'ArrowDown' ? 1 : -1)}`);
    } else if (!admin) {
      const cur = ['inbox', 'thread', 'new', 'mail'].includes(S.route.page) ? '' : S.route.page;
      const next = cycle(tabs().map((t) => t[0]), cur, k === 'ArrowRight' ? 1 : -1);
      go(base() + (next ? '/' + next : ''));
    }
    return;
  }
  if (layer === 'ctrl' && (EDITING.has(k) || k === 'Backspace') && inField()) return;   /* ctrl+backspace deletes a word in a field; elsewhere it goes back */
  const el = [...document.querySelectorAll(`[data-layer="${layer}"][data-key="${CSS.escape(k)}"]`)].find((x) => visible(x) && !x.disabled);
  if (!el) return;
  e.preventDefault();
  if (!e.repeat) el.click();
});

/* The inbox rows show their details (context, message count, projections) only while Ctrl or Command is held. */
{
  const ctrl = (on) => document.body.classList.toggle('ctrl', on);
  addEventListener('keydown', (e) => { if (e.key === 'Control' || e.key === 'Meta') ctrl(true); });
  addEventListener('keyup', (e) => { if (e.key === 'Control' || e.key === 'Meta') ctrl(false); });
  addEventListener('blur', () => ctrl(false));
}
