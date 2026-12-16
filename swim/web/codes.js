/* Verification codes (codes.py): a code a service just sent to any mailbox some workspace reads shows in a small card at
   the top of Swim, whatever workspace is on screen, with who sent it (their name, site and address). A click on the
   card copies the code and puts it away; × puts it away. Each card goes by itself once its code is 10 minutes old.
   Asked every 15 seconds, every 3 while a quick look runs. A quick look starts when the projector's browser lands on
   a sign-in page (`codesNear`, from projector.js), and when the quick bar opens (quick.js).
   Not a <dialog>: an overlay would put the projector's browser away, and that is where the code is typed. */
'use strict';

const CD = { list: [], timer: 0, asked: {} };
const CD_COPY = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>';

function codeHtml(c) {
  const min = Math.max(1, Math.ceil(c.left / 60));
  const from = [c.domain, c.address].filter(Boolean).join(' · ');
  return `<div class="cdcard" data-cd="${esc(c.id)}">
    <button class="cdcopy" data-cdcopy="${esc(c.id)}" title="Copy ${esc(c.copy)}">
      <span class="cdwho"><b>${esc(c.service)}</b><span class="mu">${esc(from)}</span></span>
      <span class="cdcode">${esc(c.code)}</span><span class="cdicon">${CD_COPY}</span></button>
    <span class="cdleft mu" title="Sent to ${esc(c.to)}">${min} min</span>
    <button class="icon cdx" data-cdx="${esc(c.id)}" aria-label="Dismiss">×</button></div>`;
}

function codesDraw() {
  let box = $('#codes');
  if (!box) {
    box = document.createElement('div'); box.id = 'codes';
    box.setAttribute('role', 'region'); box.setAttribute('aria-label', 'Verification codes'); box.setAttribute('aria-live', 'polite');
    document.body.append(box);
  }
  const html = CD.list.map(codeHtml).join('');
  if (box.dataset.html !== html) {
    box.innerHTML = html; box.dataset.html = html;
    if (typeof fit === 'function' && document.body.classList.contains('quick')) fit();   /* the quick bar's window grows to hold it */
  }
}

async function codesLoad() {
  clearTimeout(CD.timer);
  let got = null;
  try { got = await api('/codes'); } catch (err) { /* server restarting: next time */ }
  if (got) { CD.list = got.codes || []; codesDraw(); }
  CD.timer = setTimeout(codesLoad, got && got.watching ? 3000 : 15000);
}

/* The owner is signing in somewhere: look at the mailboxes every few seconds for a while (once a minute at most from here). */
async function codesWatch() {
  if (Date.now() - (CD.asked.at || 0) < 60000) return;
  CD.asked.at = Date.now();
  try { await api('/codes/watch', 'POST'); } catch (err) { return; }
  codesLoad();
}

/* projector.js: the browser's page changed. A sign-in, a code to type: the code may be on its way. */
const CD_SIGNIN = /(sign[-_ ]?in|log[-_ ]?in|signin|login|auth|verif|2fa|mfa|otp|one[-_ ]?time|challenge|passcode|connexion|code)/i;
function codesNear(s) {
  if (!s || !s.url || s.url === 'about:blank') return;
  if (CD_SIGNIN.test(s.url) || CD_SIGNIN.test(s.title || '')) codesWatch();
}

async function codeCopy(c, b) {
  try { await navigator.clipboard.writeText(c.copy); } catch (err) {
    const t = document.createElement('textarea'); t.value = c.copy; document.body.append(t); t.select();
    document.execCommand('copy'); t.remove();
  }
  const card = b.closest('.cdcard');
  if (card) { card.classList.add('copied'); card.querySelector('.cdcode').textContent = 'Copied'; }
  setTimeout(() => codeGone(c.id), 900);
}

async function codeGone(id) {
  CD.list = CD.list.filter((x) => x.id !== id);
  codesDraw();
  try { await api(`/codes/${encodeURIComponent(id)}/gone`, 'POST'); } catch (err) { /* it expires anyway */ }
}

document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-cdcopy],[data-cdx]');
  if (!b) return;
  const c = CD.list.find((x) => x.id === (b.dataset.cdcopy || b.dataset.cdx));
  if (!c) return;
  e.stopPropagation();
  if (b.dataset.cdcopy) codeCopy(c, b); else codeGone(c.id);
}, true);

setTimeout(codesLoad, 900);
