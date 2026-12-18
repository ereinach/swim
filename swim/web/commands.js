/* Commands: `!!name` words in a message, which change how Swim handles it (commands.py), and
   `/name`, a skill of the workspace's library called by the owner (agents.called).
   As one is typed in a text box, a menu above it lists the ones that match; Tab or Enter
   completes the one picked, the arrows move, Escape closes. `!!ba` and Tab gives `!!backlog`.
   Loaded before core.js, whose helpers ($, esc, api) it uses once the page is up. */
'use strict';

/* `CMD.ws`: a page that has no workspace in its route (the phone's) says which one the box is for. */
const CMD = { lists: {}, skills: {}, el: null, at: -1, hits: [], pick: 0, mark: '!!' };

/* The `!!word` or `/word` the caret is in, or null. A path (`/usr/bin`) is not one: a second slash ends it. */
function cmdWord(el) {
  const upto = el.value.slice(0, el.selectionStart), m = /(^|\s)(!!|\/)([\w.-]*)$/.exec(upto);
  if (!m || (m[2] === '!!' && /[^A-Za-z]/.test(m[3]))) return null;
  return { start: upto.length - m[3].length - m[2].length, word: m[3].toLowerCase(), mark: m[2] };
}
/* The library's skills, asked again after a minute: one added on the Agents page shows without a reload. */
async function cmdSkills(wid) {
  const had = CMD.skills[wid];
  if (had && Date.now() - had.at < 60000) return had.list;
  const list = wid ? await api(`/ws/${encodeURIComponent(wid)}/skills`).catch(() => []) : [];
  CMD.skills[wid] = { at: Date.now(), list };
  return list;
}
function cmdClose() { CMD.hits = []; if (CMD.box) CMD.box.hidden = true; }
function cmdDraw() {
  const box = CMD.box;
  if (!CMD.hits.length) return cmdClose();
  box.innerHTML = CMD.hits.map((c, i) => `<button type="button" role="option" data-i="${i}" aria-selected="${i === CMD.pick}" aria-disabled="${!!c.off}" class="${i === CMD.pick ? 'on' : ''} ${c.off ? 'off' : ''}">
    <b>${CMD.mark}${esc(c.shown)}</b><small>${esc(c.off || c.about)}</small></button>`).join('');
  box.hidden = false;
  box.querySelectorAll('button').forEach((b) => {
    b.onmousedown = (e) => { e.preventDefault(); CMD.pick = +b.dataset.i; cmdTake(); };
  });
}
async function cmdUpdate(el) {
  const w = cmdWord(el);
  if (!w) return cmdClose();
  /* per workspace: a command switched off there (People unticked for !!people) shows crossed out, with why */
  const wid = CMD.ws ? CMD.ws() : (S.route.wid || '');
  let list;
  if (w.mark === '/') list = (await cmdSkills(wid)).map((s) => ({ name: s.id, about: s.description || s.name }));
  else list = CMD.lists[wid] || (CMD.lists[wid] = await api('/commands?ws=' + encodeURIComponent(wid)).catch(() => []));
  if (cmdWord(el)?.start !== w.start) return;   /* typed on while it was asked */
  CMD.mark = w.mark;
  /* a command matches by its name or an alias, a skill by its name, then by its description; it shows under the word that matched */
  CMD.hits = list.flatMap((c) => {
    const hit = [c.name, ...(c.aliases || [])].find((n) => n.toLowerCase().startsWith(w.word));
    return hit ? [{ ...c, shown: hit }] : [];
  });
  if (w.mark === '/' && w.word) CMD.hits.push(...list.filter((c) => !c.name.toLowerCase().startsWith(w.word) && (c.name + ' ' + c.about).toLowerCase().includes(w.word)).map((c) => ({ ...c, shown: c.name })));
  CMD.at = w.start; CMD.pick = Math.min(CMD.pick, Math.max(0, CMD.hits.length - 1));
  cmdDraw();
}
function cmdTake() {
  const el = CMD.el, c = CMD.hits[CMD.pick];
  if (!c || c.off) return cmdClose();
  const end = el.selectionStart, rest = el.value.slice(end).replace(/^[\w.-]*/, '');
  const word = CMD.mark + c.shown + (rest.startsWith(' ') ? '' : ' ');
  el.value = el.value.slice(0, CMD.at) + word + rest;
  el.selectionStart = el.selectionEnd = CMD.at + word.length;
  cmdClose();
  el.dispatchEvent(new Event('input'));
}
/* Hook a text box up. `box` is the menu's element, placed by the page. */
function cmdAttach(el, box) {
  CMD.el = el; CMD.box = box; box.hidden = true;
  box.setAttribute('role', 'listbox');
  el.addEventListener('input', () => { CMD.pick = 0; cmdUpdate(el); });
  el.addEventListener('blur', cmdClose);
  /* in the capture phase: before the box's own Enter, which sends */
  el.addEventListener('keydown', (e) => {
    if (!CMD.hits.length || e.isComposing) return;
    const n = CMD.hits.length;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') CMD.pick = (CMD.pick + (e.key === 'ArrowDown' ? 1 : n - 1)) % n, cmdDraw();
    else if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey)) cmdTake();
    else if (e.key === 'Escape') cmdClose();
    else return;
    e.preventDefault(); e.stopImmediatePropagation();
  }, true);
}

/* A message's commands, as small tags. One that was off in its workspace is crossed out: it did nothing. */
const cmdTags = (names, off = []) => (names || []).length ? `<div class="cmds">${names.map((n) => (off || []).includes(n)
  ? `<span class="cmd off" title="Off in this workspace: it did nothing">!!${esc(n)}</span>` : `<span class="cmd">!!${esc(n)}</span>`).join('')}</div>` : '';
