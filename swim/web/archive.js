/* Archiving a thread. When its branch still holds work not merged, a modal asks first: merge it and archive,
   archive without merging (the branch stays), or delete the thread and everything tied to it. Every Archive
   button goes through archiveThread. */

/* `t` is a thread, or a row of a list (read again: the row may be older than the branch). Resolves to true once it
   is archived or deleted, false when the owner kept it. */
async function archiveThread(wid, t) {
  const path = `/ws/${wid}/threads/${t.id}`;
  const full = t.work !== undefined ? t : await api(path);
  if (!full.work || !full.work.ahead) { mailArchived(await api(path, 'PATCH', { archived: true })); return true; }
  return new Promise((done) => archiveAsk(wid, full, done));
}

function archiveAsk(wid, t, done) {
  const path = `/ws/${wid}/threads/${t.id}`, w = t.work, n = `${w.ahead} commit${w.ahead === 1 ? '' : 's'}`;
  const box = document.createElement('div');
  box.id = 'archmodal';
  box.innerHTML = `<div class="mailsheet small" role="dialog" aria-modal="true" aria-labelledby="archtitle">
    <h2 id="archtitle">Work waiting to be merged</h2>
    <p class="note">“${esc(t.title)}” has ${n} on <code>${esc(w.branch)}</code> not merged into <code>${esc(w.into)}</code>.</p>
    <div class="archopts">
      <button class="pill" data-arch="merge">Merge and archive<span>Into <code>${esc(w.into)}</code>, then archive.</span></button>
      <button data-arch="keep">Archive without merging<span>The branch stays: a reply brings the thread back.</span></button>
      <button class="archdel" data-arch="delete">Delete<span>The thread, its branch and the work not merged, its plan, terminals and projections. Cannot be undone.</span></button>
    </div>
    <div class="inline"><button data-arch="cancel">Cancel</button></div></div>`;
  document.body.appendChild(box);
  const close = (ok) => { box.remove(); document.removeEventListener('keydown', key); done(ok); };
  const key = (e) => { if (e.key === 'Escape') { e.preventDefault(); close(false); } };
  document.addEventListener('keydown', key);
  box.onclick = (e) => {
    if (e.target === box) return close(false);
    const b = e.target.closest('[data-arch]');
    if (!b) return;
    const how = b.dataset.arch;
    if (how === 'cancel') return close(false);
    guard(async () => {
      box.querySelectorAll('button').forEach((x) => { x.disabled = true; });
      try {
        if (how === 'delete') { await api(path, 'DELETE'); return close(true); }
        if (how === 'merge') {
          try { await api(path + '/merge', 'POST'); } catch (err) {
            if (!err.data?.conflict) throw err;
            /* the branches clash: Main settles it and merges, as the Merge button does; the thread stays open */
            CONFLICT[t.id] = err.data.into;
            await fixMerge(path, t);
            close(false);
            if (S.route.arg !== t.id) go(`${base()}/t/${t.id}`);
            return;
          }
        }
        mailArchived(await api(path, 'PATCH', { archived: true }));
        close(true);
      } finally { box.querySelectorAll('button').forEach((x) => { x.disabled = false; }); }
    });
  };
  box.querySelector('[data-arch=merge]').focus();
}

/* Dream (dream.py) archives a resolved thread by itself after a week of rest: `archives_in` on it is the days left.
   The last ones show on the line, with Keep, which leaves it until something is said there again. */
const ARCH_SOON = 3;
function archLeft(n) { return n === 0 ? 'tonight' : n === 1 ? 'in 1 day' : `in ${n} days`; }

/* A thread's line in a list, with its Archive button when it looks finished, and Dream's countdown when it is near. */
function archLine(t, row) {
  if (!t.suggest_archive || t.running || t.archived) return row;
  const n = t.archives_in, soon = n != null && n <= ARCH_SOON;
  const title = `Looks finished: ${t.suggest_archive}${n != null ? ` Swim archives it by itself ${archLeft(n)}.` : ''}`;
  return `<div class="tline ${soon ? 'soon' : ''}">${row}<button class="tarch" data-tarchive="${t.id}" title="${esc(title)}" aria-label="Archive ${esc(t.title)}">${ICON.archive}<span>${soon ? `Archive ${n === 0 ? 'tonight' : n + 'd'}` : 'Archive'}</span></button>`
    + (soon ? `<button class="tkeep" data-tkeep="${t.id}" title="Keep: Swim will not archive it by itself" aria-label="Keep ${esc(t.title)}">×</button>` : '') + '</div>';
}

async function keepThread(wid, id) { await api(`/ws/${wid}/threads/${id}/keep`, 'POST'); }
