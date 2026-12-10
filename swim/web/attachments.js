/* The documents the owner brought into a thread, opened in a modal by a click on one. With several in the
   thread, the modal is a carousel of them all, in order, starting at the one clicked: the arrows, the arrow keys
   or the dots move through it. Each is drawn as the projector draws its kind (SHOWS, projector.js). A click with
   Cmd, Ctrl or Shift still opens the file in a tab. */
document.addEventListener('click', (e) => {
  const a = e.target.closest('a.file[data-att]');
  if (!a || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  const seen = new Set(), list = [];
  (a.closest('.msgs') || document).querySelectorAll('a.file[data-att]').forEach((x) => {
    if (seen.has(x.dataset.att)) return;
    seen.add(x.dataset.att);
    list.push({ id: x.dataset.att, name: x.dataset.name, title: x.dataset.name, size: +x.dataset.size || 0, src: x.getAttribute('href') });
  });
  attOpen(list, Math.max(0, list.findIndex((f) => f.id === a.dataset.att)));
});

/* `above`: the part of the page to stay clear of (the message box, for the documents waiting in it): the modal
   then takes all the height over it, and leaves the box to type in. */
/* The documents waiting in the message box (`files`, each with the address it is read from, `src`): a click on one
   opens them above the box. dock.js and the phone (m/mobile.js) both draw their chips with `data-pend`. */
function attPending(files, box) {
  box.querySelectorAll('[data-pend]').forEach((x) => {
    x.onclick = (e) => {
      if (e.target.closest('button')) return;
      const list = files.filter((f) => f.src).map((f) => ({ id: f.src, name: f.name, title: f.name, size: f.size || 0, src: f.src }));
      const at = list.findIndex((f) => f.src === files[+x.dataset.pend]?.src);
      if (at >= 0) attOpen(list, at, box.closest('form') || box);
    };
  });
  if (!files.length) $('#attmodal.above')?.close();
}
function attOpen(list, at, above) {
  $('#attmodal')?.close();
  /* above the message box, the box stays usable (a popover); else a modal */
  const box = overlay('attmodal', { modal: !above });
  const many = list.length > 1;
  box.innerHTML = `<div class="attsheet" role="dialog" aria-modal="true" aria-labelledby="atttitle">
    <div class="atttop"><h2 id="atttitle"></h2><small class="mu" id="attcount"></small>
      <a class="pill" id="attraw" target="_blank" rel="noopener">Open in a tab</a><button id="attclose" aria-label="Close">&times;</button></div>
    <div class="attbody">${many ? '<button class="attnav prev" data-step="-1" aria-label="Previous">&lsaquo;</button>' : ''}<div class="attshow" id="attshow"></div>${many ? '<button class="attnav next" data-step="1" aria-label="Next">&rsaquo;</button>' : ''}</div>
    ${many ? `<div class="attdots">${list.map((f, i) => `<button data-to="${i}" aria-label="${esc(f.name)}" title="${esc(f.name)}"></button>`).join('')}</div>` : ''}</div>`;
  if (above) {
    box.classList.add('above');
    box.style.setProperty('--below', Math.max(0, window.innerHeight - above.getBoundingClientRect().top) + 'px');
  }
  const show = (i) => {
    at = (i + list.length) % list.length;
    const f = list[at], el = $('#attshow');
    $('#atttitle').textContent = f.name;
    $('#attcount').textContent = many ? `${at + 1} of ${list.length} · ${fileSize(f.size)}` : fileSize(f.size);
    $('#attraw').href = f.src;
    box.querySelectorAll('[data-to]').forEach((d) => d.classList.toggle('on', +d.dataset.to === at));
    el.innerHTML = '';
    Promise.resolve(SHOWS.find((k) => k.test(f)).draw(el, f, f.src))
      .catch((err) => { if (list[at] === f) el.innerHTML = `<div class="pscroll mu">${esc(err.message)}</div>`; });
  };
  const close = () => { box.remove(); document.removeEventListener('keydown', key, true); };
  const key = (e) => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
    else if (many && (e.key === 'ArrowLeft' || e.key === 'ArrowRight') && !(above && document.activeElement?.matches('input, textarea'))) { e.preventDefault(); e.stopPropagation(); show(at + (e.key === 'ArrowLeft' ? -1 : 1)); }
  };
  document.addEventListener('keydown', key, true);
  box.onclick = (e) => {
    if (e.target === box || e.target.closest('#attclose')) return close();
    const s = e.target.closest('[data-step]'), d = e.target.closest('[data-to]');
    if (s) show(at + +s.dataset.step);
    else if (d) show(+d.dataset.to);
  };
  box.close = close;
  show(at);
  if (!above) $('#attclose').focus();
}
