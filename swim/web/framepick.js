/* Annotate inside an HTML page shown in the projector. The page runs in a sandbox Swim cannot reach into, so the server
   adds this script to it, after pick.js (projector.with_find): Swim's Annotate (annotate.js) asks by postMessage, the owner
   points at a part here, and what was picked goes back, with the part of the frame its picture takes (`crop`). The outline
   stays until Swim says `clear`, once the picture is taken. Option pressed and let go here is told to Swim too. Nothing of the page is changed. */
(() => {
  if (window.parent === window) return;
  const { pick, crop } = module.exports;
  addEventListener('message', async (e) => {
    const m = e.source === parent && e.data && e.data.swimPick;
    if (!m) return;
    if (m.do === 'stop') { if (window.__swimPick) window.__swimPick.stop(null); return; }
    if (m.do === 'clear') { if (window.__swimPick) window.__swimPick.clear(); return; }
    if (m.do !== 'start') return;
    const found = await pick();
    parent.postMessage({ swimFrame: { picked: found, id: m.id, crop: found ? crop(found.rect, found.viewport) : null } }, '*');
  });
  /* Option held in the page: Swim's Annotate while it is held (annotate.js, annotateOption) */
  const option = (e) => {
    if (e.key === 'Alt' && !e.ctrlKey && !e.metaKey && !e.shiftKey) { if (!e.repeat) parent.postMessage({ swimFrame: { option: e.type === 'keydown' ? 'down' : 'up' } }, '*'); }
    else if (e.type === 'keydown' && e.altKey) parent.postMessage({ swimFrame: { option: 'combo' } }, '*');
  };
  addEventListener('keydown', option, true);
  addEventListener('keyup', option, true);
})();
