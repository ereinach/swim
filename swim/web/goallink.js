/* The goal a thread works toward (goallink.py), a line under its title while today has a list: "For your goal", then a
   choice among today's goals here and the week's, "a side quest" (off Home, in Threads only) or back to what Swim
   finds by itself. Swim links a thread when it names it; the owner's choice here stays. */
function goalLine(t) {
  const g = t.for_goal;
  if (!g || t.archived || t.parent) return '';   /* no list today; a sub-thread follows its parent */
  const val = (o) => o.task ? `task:${o.task}` : `week:${o.week}`;
  const own = g.link && (g.link.task || g.link.week) ? val(g.link) : '';
  const side = g.by === 'you' && g.link && !own;
  const tied = g.text && !own;   /* a task of the list names this thread */
  const opts = [
    `<option value="" ${!own && !side ? 'selected' : ''}>${tied ? esc(g.text) : 'no goal found'}</option>`,
    ...g.options.map((o) => `<option value="${esc(val(o))}" ${val(o) === own ? 'selected' : ''}>${esc(o.text)}${o.week ? ' (week)' : ''}</option>`),
    `<option value="none" ${side ? 'selected' : ''}>a side quest</option>`,
  ];
  const says = side ? 'You said so: it stays out of Home.' : own ? (g.by === 'you' ? 'You linked it.' : 'Swim linked it when it named the thread. Change it if it is wrong.') : tied ? 'One of its tasks is on your list.' : 'Not on your list: it shows in Threads, not in Home.';
  return `<span title="${esc(says)}">${g.text ? 'For your goal' : 'Goal'}: <select class="goalpick" data-goal="${esc(t.id)}" aria-label="The goal this thread works toward">${opts.join('')}</select></span>`;
}
document.addEventListener('change', async (e) => {
  const s = e.target.closest && e.target.closest('select[data-goal]');
  if (!s) return;
  const v = s.value, [kind, id] = v.split(/:(.*)/);
  const body = !v ? { clear: true } : v === 'none' ? { none: true } : { [kind]: id };
  try { await api(`/ws/${(S.thread || {}).workspace || S.route.wid}/threads/${s.dataset.goal}/goal`, 'PUT', body); } catch (err) { alert(err.message); }
  if (typeof thread === 'function' && (S.thread || {}).id === s.dataset.goal) thread(false).catch(() => {});
});
