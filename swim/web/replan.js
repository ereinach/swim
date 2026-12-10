/* The plan check (swim/replan.py): under a reply that sent no plan, the steps Swim ticked as done after reading it,
   each with the words of the reply that show it, and Undo to put one back as it was. Drawn by blockCard (blocks.js). */
'use strict';

function replanCard(t, m) {
  const items = m.replan || [];
  if (!items.length) return '';
  const left = items.filter((k) => !k.undone).length;
  return `<div class="block replan"><div class="top"><span>${left ? `${left} plan step${left === 1 ? '' : 's'} ticked from this reply` : 'Plan steps put back'}</span></div>
    <ul>${items.map((k) => `<li class="${k.undone ? 'undone' : ''}"><span class="what"><b>${esc(k.title)}</b><small class="mu">“${esc(k.quote)}”</small></span>
      ${k.undone ? '<span class="mu">put back</span>' : `<button data-replan="${esc(k.id)}" data-mid="${m.id}" title="Not done: put the step back as it was">Undo</button>`}</li>`).join('')}</ul></div>`;
}

document.addEventListener('click', (e) => {
  const b = e.target.closest && e.target.closest('[data-replan]');
  if (!b) return;
  guard(async () => {
    b.disabled = true;
    await api(`${bpath()}/replan/undo`, 'POST', { message: Number(b.dataset.mid), step: b.dataset.replan });
    await thread(false);
  });
});
