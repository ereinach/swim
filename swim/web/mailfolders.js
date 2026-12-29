'use strict';
/* Sent and Drafts, in the Messages tab: two tabs at the right of the priority panels, apart from them, as Gmail keeps
   its folders apart from its tabs. A panel says how urgent a mail is; these say where a mail is, so they sit after a
   divider rather than among the panels, and the top tabs (Home, Threads, Archived) stay as they are.
   The list is asked of the mailbox when the tab is opened, a page at a time (mailfolders.py); the page's own refreshes
   draw what it holds and ask nothing more. Sent opens a conversation; a draft opens where it is edited: a reply in its
   conversation (its card there), a new email in the Cmd+M sheet (newmail.js), sent as that draft. Discard is two clicks. */
const FOLDERS = [['sent', 'Sent'], ['drafts', 'Drafts']];
const FOLDER_PAGE = 25, FOLDER_STALE = 60000;
const folderKey = (wid) => `swim.folder.${wid}`;
const FOLDER = {};   /* per workspace and folder: { got, limit, at, loading, error, note } */
function mailFolder(wid) {
  const f = localStorage.getItem(folderKey(wid));
  return FOLDERS.some(([k]) => k === f) ? f : '';
}
function mailFolderTabs() {
  const on = mailFolder(S.route.wid);
  return `<span class="mfolders">${FOLDERS.map(([k, label]) => `<button role="tab" aria-selected="${k === on}" class="${k === on ? 'on' : ''}" data-folder="${k}">${label}</button>`).join('')}</span>`;
}
function folderState(wid, kind) { return FOLDER[`${wid}:${kind}`] ||= { got: null, limit: FOLDER_PAGE, at: 0, loading: false, error: '', note: '' }; }
async function folderLoad(wid, kind) {
  const f = folderState(wid, kind);
  if (f.loading) return;
  f.loading = true;
  try { f.got = await api(`/ws/${wid}/mailfolders/${kind}?limit=${f.limit}`); f.error = ''; f.at = Date.now(); } catch (x) { f.error = x.message; } finally { f.loading = false; }
  if (S.route.page === 'inbox' && S.route.wid === wid && mailFolder(wid) === kind) inbox(false).catch(() => {});
}
/* The pure part: the rows' HTML from a listing (tested in tests/desktop/mailfolders.test.js). */
function folderRows(kind, got, at = '#') {
  const rows = (got && got.rows) || [];
  const to = (r) => esc(r.to.length ? r.to.join(', ') : '(no recipient)');
  if (!rows.length) return `<div class="empty"><span>${kind === 'sent' ? 'Nothing sent from these mailboxes yet.' : 'No drafts.'}</span></div>`;
  return `<div class="section">${rows.map((r, i) => kind === 'sent'
    ? `<button class="row mailrow" data-go="${at}/m/${esc(r.key)}" title="Open the conversation">
        <span class="from"><span class="nm">To: ${to(r)}</span></span>
        <span class="text"><span class="title">${esc(r.subject)}</span><span class="preview">${esc(r.snippet)}</span></span>
        <span class="cond"></span><span class="time cond">${when(r.date)}</span></button>`
    : `<div class="mailline"><button class="row mailrow" data-fdraft="${i}" title="Edit the draft">
        <span class="from"><span class="nm"><span class="mdraftword">Draft</span> ${to(r)}</span></span>
        <span class="text"><span class="title">${esc(r.subject)}</span><span class="preview">${esc(r.snippet)}</span></span>
        <span class="cond">${r.files ? 'Attachment' : ''}</span><span class="time cond">${when(r.date)}</span></button>
        <button class="icon mailoutrow" data-fdrop="${i}" title="Discard this draft" aria-label="Discard the draft ${esc(r.subject)}">×</button></div>`).join('')}</div>`;
}
/* What the Messages tab shows for a folder: drawn from what is held, asked again when the tab is opened (`fresh`)
   and what is held is older than a minute, or never asked. */
function mailFolderList(wid, fresh) {
  const kind = mailFolder(wid), f = folderState(wid, kind);
  if (!f.got || (fresh && Date.now() - f.at > FOLDER_STALE)) folderLoad(wid, kind);
  if (!f.got) return f.error ? `<div class="empty"><span>${esc(f.error)}</span></div>` : '<div class="empty"><span>Asking the mailbox…</span></div>';
  const errs = [f.error, ...(f.got.errors || [])].filter(Boolean);
  return `${f.note ? `<div class="mu mfnote" role="status">${esc(f.note)}</div>` : ''}${errs.length ? `<div class="mu mfnote" role="status">Not all was read: ${esc(errs.join('; '))}</div>` : ''}`
    + folderRows(kind, f.got, base())
    + (f.got.more ? `<button class="more mu" id="foldermore"${f.loading ? ' disabled' : ''}>${f.loading ? 'Asking the mailbox…' : `Show ${FOLDER_PAGE} more`}</button>` : '');
}
function mailFolderWire(wid) {
  document.querySelectorAll('#list [data-folder]').forEach((b) => {
    b.onclick = () => { localStorage.setItem(folderKey(wid), b.dataset.folder); folderState(wid, b.dataset.folder).note = ''; inbox(false); };
  });
  const kind = mailFolder(wid);
  if (!kind) return;
  const f = folderState(wid, kind), rows = (f.got && f.got.rows) || [];
  if ($('#foldermore')) $('#foldermore').onclick = () => { f.limit += FOLDER_PAGE; folderLoad(wid, kind); inbox(false); };
  document.querySelectorAll('#list [data-fdraft]').forEach((b) => {
    b.onclick = () => guard(async () => {
      const r = rows[+b.dataset.fdraft];
      b.disabled = true;
      try {
        const d = await api(`/ws/${wid}/mailfolders/drafts/open?${new URLSearchParams({ account: r.account, mid: r.mid })}`);
        if (d.reply) { go(`${base()}/m/${d.key}`); return; }
        if (d.files) { f.note = `"${r.subject}" has files: edit it in the mailbox, so they stay on it.`; inbox(false); return; }
        newMail({ ...d, done: () => { f.at = 0; folderLoad(wid, kind); } });
      } catch (x) { f.note = x.message; inbox(false); } finally { b.disabled = false; }
    });
  });
  document.querySelectorAll('#list [data-fdrop]').forEach((b) => {
    b.onclick = () => guard(async () => {
      if (!b.dataset.sure) { b.dataset.sure = '1'; b.textContent = 'Discard?'; b.classList.add('sure'); setTimeout(() => { if (b.isConnected) { delete b.dataset.sure; b.textContent = '×'; b.classList.remove('sure'); } }, 3000); return; }
      const r = rows[+b.dataset.fdrop];
      b.disabled = true;
      try { await api(`/ws/${wid}/mailfolders/drafts/discard`, 'POST', { account: r.account, mid: r.mid }); f.got = { ...f.got, rows: rows.filter((x) => x !== r) }; f.note = ''; }
      catch (x) { f.note = x.message; }
      folderLoad(wid, kind);
    });
  });
}
/* A priority panel picked leaves the folder: before inbox.js's own click, which draws it. */
if (typeof document !== 'undefined') document.addEventListener('click', (e) => {
  if (e.target.closest && e.target.closest('#list .panels [data-panel]') && S.route.wid) localStorage.removeItem(folderKey(S.route.wid));
}, true);
if (typeof module !== 'undefined') module.exports = { folderRows };
