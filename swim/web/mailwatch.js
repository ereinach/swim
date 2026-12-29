'use strict';

/* ---------------------------------------------------------------- a conversation on screen, kept up to date
   Mail comes in about a minute after it reached the mailbox (mailwatch.py), and the pulse names the workspace. A
   conversation open then takes in its new messages without a reload: `tick` (app.js) calls mailLive, which reads the
   conversation again and adds only the messages not drawn yet, below the last one. The reply being written, the
   messages opened or folded and the scroll stay as they are. It asks at most every MAIL_LIVE.gap, and only when
   something else than a thread changed in the workspace (`only` null): a turn running elsewhere asks nothing. */
const MAIL_LIVE = { gap: 15000, at: 0, busy: false };

/* The messages of `ms` not drawn yet (`drawn`, their keys), in order; a draft is the reply bar's, never one of them. */
function mailNew(drawn, ms) {
  return (ms || []).filter((m) => m.key && !m.draft && !drawn.has(m.key));
}

async function mailLive(only) {
  if (only || MAIL_LIVE.busy || Date.now() - MAIL_LIVE.at < MAIL_LIVE.gap) return;
  const root = $('#main .mailmsgs'), wid = S.route.wid, ck = S.route.arg;
  if (!root) return;
  MAIL_LIVE.busy = true; MAIL_LIVE.at = Date.now();
  try {
    const c = await api(`/ws/${wid}/mail/${encodeURIComponent(ck)}`);
    if (S.route.page !== 'mail' || S.route.wid !== wid || S.route.arg !== ck || !root.isConnected) return;
    const drawn = new Set([...root.querySelectorAll('.mailmsg')].map((el) => el.dataset.mk));
    const fresh = mailNew(drawn, c.messages);
    if (!fresh.length) return;
    const after = [...root.querySelectorAll('.mailmsg:not(.isdraft)')].pop();
    root.querySelectorAll('.mailmsg.last').forEach((el) => el.classList.remove('last'));
    const html = fresh.map((m, i) => mailMessage(m, i === fresh.length - 1, true)).join('');
    if (after) after.insertAdjacentHTML('afterend', html); else root.insertAdjacentHTML('afterbegin', html);
    const by = Object.fromEntries(fresh.map((m) => [m.key, m]));
    root.querySelectorAll('.mailmsg').forEach((el) => {
      const m = by[el.dataset.mk];
      if (!m) return;
      const box = el.querySelector('.mailhtml');
      if (m.html && box && !box.firstChild) mailFrame(box, m);
      el.querySelector('.mailtop-line').onclick = (e) => {
        if (e.target.closest('a') || String(getSelection()).trim()) return;
        el.classList.toggle('open');
      };
    });
    mailFaces(root);
  } catch (err) { /* gone meanwhile, or the server restarting: the next pulse tries again */ }
  finally { MAIL_LIVE.busy = false; }
}
