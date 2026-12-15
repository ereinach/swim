'use strict';
/* The phone stays awake while the owner uses Swim: the Screen Wake Lock API keeps the screen on, so it does not lock
   30 seconds after the last touch. Held while one of these is true, checked at each touch and every few seconds:
   - the owner touched, typed or scrolled in the last USE_MS;
   - a voice session is on (the owner talks, nothing is touched);
   - the thread on screen has its agent at work, up to WAIT_MS after the last touch (the owner waits for the reply).
   Otherwise it is let go, and the phone locks as it usually does. The browser lets it go by itself when the page leaves
   the screen; it is asked again on return. Needs a secure page (HTTPS, or localhost); where the API is missing
   (an old iPhone, before iOS 16.4, or 18.4 for an app on the home screen) nothing happens. */
const AWAKE = { USE_MS: 2 * 60e3, WAIT_MS: 10 * 60e3, EVERY_MS: 5e3, lock: null, asking: false, touched: Date.now() };

/* Pure: whether the screen should stay on. */
function awakeWanted({ now, touched, voice, working }) {
  if (voice) return true;
  if (now - touched < AWAKE.USE_MS) return true;
  return !!working && now - touched < AWAKE.WAIT_MS;
}

async function awakeCheck() {
  if (!('wakeLock' in navigator) || document.hidden) return;
  const want = awakeWanted({
    now: Date.now(), touched: AWAKE.touched,
    voice: typeof voiceLive === 'function' && !!voiceLive(),
    working: typeof S !== 'undefined' && !!S.thread?.running,   /* S.thread is the thread on screen, null elsewhere */
  });
  if (want && !AWAKE.lock && !AWAKE.asking) {
    AWAKE.asking = true;
    try {
      const lock = await navigator.wakeLock.request('screen');
      AWAKE.lock = lock;
      lock.addEventListener('release', () => { if (AWAKE.lock === lock) AWAKE.lock = null; });
    } catch { /* refused: low battery, not a secure page */ } finally { AWAKE.asking = false; }
  } else if (!want && AWAKE.lock) {
    const lock = AWAKE.lock; AWAKE.lock = null;
    lock.release().catch(() => {});
  }
}

function awakeUse() { AWAKE.touched = Date.now(); awakeCheck(); }
for (const e of ['pointerdown', 'keydown', 'touchstart', 'scroll', 'wheel'])
  document.addEventListener(e, awakeUse, { passive: true, capture: true });
document.addEventListener('visibilitychange', () => { if (!document.hidden) awakeUse(); });
window.addEventListener('pageshow', awakeUse);
setInterval(awakeCheck, AWAKE.EVERY_MS);
awakeCheck();
