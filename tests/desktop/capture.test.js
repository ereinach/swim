/* The microphone and the camera in use (desktop/capture.js, desktop/capture-preload.js): what a pane says, summed per
   workspace, and the hook a page runs, followed with a fake page. */
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const capture = require('../../desktop/capture');
const { hook } = require('../../desktop/capture-preload');

test('what a pane says: the microphone, the camera, both or neither', () => {
  assert.deepEqual(capture.read('10'), { mic: true, cam: false });
  assert.deepEqual(capture.read('01'), { mic: false, cam: true });
  assert.deepEqual(capture.read('11'), { mic: true, cam: true });
  assert.deepEqual(capture.read('nonsense'), { mic: false, cam: false });
});

test('summed per workspace: only the ones with something in use', () => {
  const got = capture.tally([
    { wid: 'a', capture: { mic: true, cam: false } },
    { wid: 'a', capture: { mic: false, cam: true } },
    { wid: 'b', capture: { mic: false, cam: false } },
    { wid: 'c', capture: null },
  ]);
  assert.deepEqual(got, { a: { mic: true, cam: true } });
});

function page() {
  class Track {
    constructor(kind) { this.kind = kind; this.readyState = 'live'; this.on = []; }
    addEventListener(n, fn) { if (n === 'ended') this.on.push(fn); }
    stop() { this.readyState = 'ended'; }
    clone() { return new Track(this.kind); }
    end() { this.readyState = 'ended'; for (const fn of this.on) fn(); }
  }
  class Devices { getUserMedia(c) { const t = []; if (c.audio) t.push(new Track('audio')); if (c.video) t.push(new Track('video')); return Promise.resolve({ getTracks: () => t }); } }
  const said = [];
  const win = { MediaDevices: Devices, MediaStreamTrack: Track, CustomEvent: class { constructor(n, o) { this.type = n; this.detail = o.detail; } },
    dispatchEvent: (e) => said.push(e.detail) };
  hook('k', win);
  return { md: new Devices(), said };
}

test('a page that takes the microphone and the camera, then lets them go', async () => {
  const { md, said } = page();
  const s = await md.getUserMedia({ audio: true, video: true });
  assert.deepEqual(said, ['10', '11']);
  const [mic, cam] = s.getTracks();
  cam.stop();
  assert.equal(said.at(-1), '10');
  const copy = mic.clone();
  mic.stop();
  assert.equal(said.at(-1), '10', 'a copy of the track still holds the microphone');
  copy.end();
  assert.equal(said.at(-1), '00');
});
