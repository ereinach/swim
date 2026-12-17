/* The microphone and the camera in use: a blinking red dot, top left of the workspace's square on the rail, while
   anything of that workspace holds one. Two sources: its browser panes (the desktop window says which, desktop/capture.js),
   and Swim's own page (voice), whose getUserMedia is followed here and counted for the
   workspace on screen when it was asked. A project's lights its workspace's square, as its other news does (railEntry). */
const CAPTURE = { panes: {}, own: new Map() };   /* panes: { <wid>: { mic, cam } }; own: a track of this page -> its workspace */

/* The workspaces with something in use now: { <wid>: { mic, cam } }, a project counted on its workspace. */
function captureNow() {
  const out = {}, put = (wid, mic, cam) => {
    const w = (S.workspaces || []).find((x) => x.id === wid), at = w && w.under ? w.under : wid;
    const o = out[at] || (out[at] = { mic: false, cam: false });
    o.mic = o.mic || !!mic; o.cam = o.cam || !!cam;
  };
  for (const [wid, c] of Object.entries(CAPTURE.panes || {})) if (c && (c.mic || c.cam)) put(wid, c.mic, c.cam);
  for (const [t, wid] of CAPTURE.own) {
    if (t.readyState !== 'live') { CAPTURE.own.delete(t); continue; }
    put(wid, t.kind === 'audio', t.kind === 'video');
  }
  return out;
}

/* On the rail as drawn (chrome() calls it after each redraw, and a change calls it again). */
function captureDraw() {
  const now = captureNow();
  for (const b of document.querySelectorAll('#rail .list .ws')) {
    const wid = (b.dataset.go || '').replace(/^#\/w\//, ''), c = now[wid], chip = b.querySelector('.chip');
    if (!chip) continue;
    let dot = chip.querySelector('.rec');
    if (!c) { if (dot) dot.remove(); chip.classList.remove('recording'); continue; }
    const what = c.mic && c.cam ? 'microphone and camera in use' : c.mic ? 'microphone in use' : 'camera in use';
    if (!dot) { dot = document.createElement('span'); dot.className = 'rec'; chip.prepend(dot); }
    dot.title = what;
    chip.classList.add('recording');
    const label = (b.getAttribute('aria-label') || '').replace(/, (microphone and camera|microphone|camera) in use$/, '');
    b.setAttribute('aria-label', `${label}, ${what}`);
  }
}

/* Swim's own page: each track it gets is the workspace's on screen, until it is stopped or ends. */
(() => {
  const MD = window.MediaDevices, MST = window.MediaStreamTrack;
  if (!MD || !MD.prototype.getUserMedia || !MST) return;
  const gum = MD.prototype.getUserMedia;
  MD.prototype.getUserMedia = function (...args) {
    const wid = (S.route && S.route.wid) || 'zero';
    return gum.apply(this, args).then((s) => {
      for (const t of s.getTracks()) { CAPTURE.own.set(t, wid); t.addEventListener('ended', captureDraw); }
      captureDraw();
      return s;
    });
  };
  const stop = MST.prototype.stop;
  MST.prototype.stop = function (...args) { const r = stop.apply(this, args); if (CAPTURE.own.has(this)) { CAPTURE.own.delete(this); captureDraw(); } return r; };
})();

/* The desktop window's panes: asked once, then told at each change (an older window has neither). */
(() => {
  const b = window.swimDesktop && window.swimDesktop.browser;
  if (!b || typeof b.onCapture !== 'function') return;
  b.onCapture((now) => { CAPTURE.panes = now || {}; captureDraw(); });
  b.capturing().then((now) => { CAPTURE.panes = now || {}; captureDraw(); }).catch(() => {});
})();
