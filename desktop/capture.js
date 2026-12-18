/* The microphone and the camera in use, per workspace: a page of a workspace's browser pane that holds one (a meeting,
   a dictation…) puts a blinking red dot on that workspace's square of the rail (web/capture.js). Each pane says it
   itself (capture-preload.js); main.js keeps what each said on its view (`v.capture`) and sends the sum to Swim's pages.
   Pure but `watch`. */
'use strict';

const path = require('path');

/* What a pane said: "10" the microphone, "01" the camera, "11" both; anything else, neither. */
function read(s) {
  const m = /^([01])([01])$/.exec(String(s || ''));
  return m ? { mic: m[1] === '1', cam: m[2] === '1' } : { mic: false, cam: false };
}

/* One { wid, capture } per pane: the workspaces with something in use, { <wid>: { mic, cam } }. */
function tally(list) {
  const out = {};
  for (const { wid, capture } of list) {
    if (!capture || (!capture.mic && !capture.cam)) continue;
    const o = out[wid] || (out[wid] = { mic: false, cam: false });
    o.mic = o.mic || !!capture.mic;
    o.cam = o.cam || !!capture.cam;
  }
  return out;
}

/* Called once per browser profile (main.js, profile()): every page of it, at its start, runs the preload (this one,
   or another of this folder: dialogs-preload.js). */
function watch(ses, name = 'capture-preload.js') {
  const file = path.join(__dirname, name);
  try {
    if (typeof ses.registerPreloadScript === 'function') ses.registerPreloadScript({ type: 'frame', filePath: file });
    else ses.setPreloads([...ses.getPreloads(), file]);
  } catch (err) { console.error('Preload:', name, err); }
}

module.exports = { read, tally, watch };
