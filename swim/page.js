/* What the pilot runs inside a page: `look` reads it (its text, and its links, buttons and fields, each marked with a
   ref to name it by) and `touch` does one thing to a part. Sent to the page as text: they get nothing from Swim.

   One file for the two browsers the pilot acts in, so both read and click the same way: the desktop window's pane
   (desktop/pilot.js, which requires it) and the server's own browser (swim/headless.py, which sends its text).
   Kept in the Python package, so a Swim installed without the desktop window still has it.

   Two rules are kept here, whatever was asked: a password field is never typed in, and a click that looks final
   (FINAL) is not done until the owner allowed it (`sure`). Filling a form is the agent's to do; only its sending
   is the owner's: a button that moves a form on a step (STEP: Next, Continue, Search, Sign in…) is clicked, and Enter in
   a search field is pressed, without asking. */
'use strict';

/* What a final step is called, in English and French. A word of a label is enough: asking once too often is the safe side.
   "File" counts as the label's first word only (File the return, not Choose file); "sign" not in Sign in, up, out. */
const FINAL = /^\s*file\b|\b(submit|send|pay|confirm|transmit|delete|remove|buy|order|purchase|sign(?!\s*(in|up|out|on)\b)|authorize|approve|transfer|soumettre|envoyer|payer|produire|confirmer|transmettre|supprimer|acheter|commander|signer|autoriser|approuver|virer|valider)\b/i;

/* What a button that only moves a form on is called. A submit button with such a label, and no word of FINAL, is clicked
   without asking: the page that comes next is still the agent's to fill, and its final button asks. */
const STEP = /\b(next|continue|proceed|search|find|go|back|previous|save|calculate|preview|review|check|verify|apply|add|update|refresh|filter|sort|upload|log\s*in|sign\s*(in|up|on)|suivant|continuer|poursuivre|rechercher|chercher|retour|précédent|enregistrer|sauvegarder|calculer|aperçu|vérifier|appliquer|ajouter|actualiser|filtrer|trier|téléverser|se connecter|connexion)\b/i;

/* In the page: whether pressing Enter where the cursor is may send something. Not in a search field. */
function enterSends() {
  const el = document.activeElement;
  if (!el || el === document.body) return false;
  const role = (el.getAttribute('role') || '').toLowerCase(), name = (el.getAttribute('name') || '').toLowerCase();
  const search = el.type === 'search' || role === 'searchbox' || role === 'combobox' || ['q', 'query', 'search', 's'].includes(name)
    || !!el.closest('[role=search], search');
  return !search;
}

/* In the page: its text, and its links, buttons and fields, each marked with a ref to name it by. */
function look() {
  const seen = (el) => { const r = el.getClientRects(); const s = getComputedStyle(el); return r.length && s.visibility !== 'hidden' && s.display !== 'none'; };
  const clean = (t) => String(t || '').replace(/\s+/g, ' ').trim().slice(0, 160);
  const name = (el) => {
    const id = el.getAttribute('id'), by = el.getAttribute('aria-labelledby');
    const lab = (id && document.querySelector(`label[for="${CSS.escape(id)}"]`)) || el.closest('label') || (by && document.getElementById(by.split(' ')[0]));
    return clean(el.getAttribute('aria-label') || (lab && lab.innerText) || el.getAttribute('placeholder') || el.innerText
      || (['submit', 'button', 'reset'].includes(el.type) && el.value) || el.getAttribute('title') || el.getAttribute('name') || el.getAttribute('alt'));
  };
  const kind = (el) => {
    const tag = el.tagName.toLowerCase(), role = el.getAttribute('role');
    if (tag === 'a') return 'link';
    if (tag === 'select' || tag === 'textarea') return tag;
    if (tag === 'input') return ['checkbox', 'radio', 'password', 'file'].includes(el.type) ? el.type : ['submit', 'button', 'reset', 'image'].includes(el.type) ? 'button' : 'input';
    if (el.isContentEditable) return 'textarea';
    return role && role !== 'button' ? role : 'button';
  };
  document.querySelectorAll('[data-swim-ref]').forEach((el) => el.removeAttribute('data-swim-ref'));
  const parts = [];
  for (const el of document.querySelectorAll('a[href], button, input:not([type=hidden]), select, textarea, summary, [contenteditable=""], [contenteditable=true], [role=button], [role=link], [role=checkbox], [role=radio], [role=tab], [role=menuitem], [role=option]')) {
    if (parts.length >= 300 || !seen(el)) continue;
    const k = kind(el), part = { ref: parts.length + 1, kind: k, label: name(el) };
    el.setAttribute('data-swim-ref', part.ref);
    if (k === 'input' || k === 'textarea') part.value = clean(el.isContentEditable ? el.innerText : el.value);
    if (k === 'select') { part.value = clean((el.selectedOptions[0] || {}).text); part.options = [...el.options].slice(0, 60).map((o) => clean(o.text)); }
    if (k === 'checkbox' || k === 'radio') part.on = el.matches('input') ? el.checked : el.getAttribute('aria-checked') === 'true';
    if (el.disabled || el.getAttribute('aria-disabled') === 'true') part.off = true;
    if (el.required) part.required = true;
    parts.push(part);
  }
  const text = (document.body ? document.body.innerText : '').replace(/[ \t]+/g, ' ').replace(/\n\s*\n+/g, '\n').trim();
  return { url: location.href, title: document.title, text: text.slice(0, 12000), cut: text.length > 12000, parts,
    frames: document.querySelectorAll('iframe').length };
}

/* In the page: do one thing to the part with that ref. Answers { ok }, { error } or { final: what it is, why: the rule that held it }, not done. */
function touch(cmd, finalSource, stepSource) {
  const FINAL = new RegExp(finalSource, 'i');   /* given as text: in the page there is only this function */
  const STEP = stepSource ? new RegExp(stepSource, 'i') : null;
  const el = document.querySelector(`[data-swim-ref="${Number(cmd.ref)}"]`);
  if (!el) return { error: `There is no part ${cmd.ref} on this page any more: read it again.` };
  const label = (el.getAttribute('aria-label') || el.innerText || el.value || el.getAttribute('title') || el.getAttribute('name') || '').replace(/\s+/g, ' ').trim().slice(0, 160);
  if (el.disabled) return { error: `"${label}" is switched off on the page.` };
  const say = (type) => el.dispatchEvent(new Event(type, { bubbles: true }));
  const set = (value) => {   /* through the element's own setter, so a page that watches its fields (React…) sees it */
    const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : el.tagName === 'SELECT' ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
    say('input'); say('change');
  };
  el.scrollIntoView({ block: 'center' });
  if (cmd.do === 'click') {
    /* It sends a form only when it has one: a <button> with no type is "submit" to the DOM even outside any form, where a
       click sends nothing (a page's Show more, Show transcript, a tab). */
    const submits = !!el.form && (el.type === 'submit' || el.type === 'image');
    const step = submits && STEP && label && STEP.test(label);   /* Next, Continue, Search: the form is not sent for good */
    const word = label.match(FINAL);
    const why = word ? `its label says "${word[0].trim()}"` : submits && !step ? 'it sends its form' : '';
    if (!cmd.sure && why) return { final: `Click "${label || 'a button that sends its form'}"`, why };
    el.click();
    return { ok: true };
  }
  if (cmd.do === 'fill') {
    if (el.type === 'password') return { error: 'The owner types passwords themselves: ask them to sign in, then carry on.' };
    if (el.isContentEditable) { el.focus(); el.innerText = String(cmd.text); say('input'); return { ok: true }; }
    if (!('value' in el) || el.tagName === 'SELECT') return { error: `"${label}" is not a field to type in.` };
    el.focus(); set(String(cmd.text)); el.blur();
    return { ok: true };
  }
  if (cmd.do === 'select') {
    if (el.tagName !== 'SELECT') return { error: `"${label}" is not a list of options: click it instead.` };
    const want = String(cmd.value).trim().toLowerCase();
    const opt = [...el.options].find((o) => o.text.trim().toLowerCase() === want || o.value.toLowerCase() === want);
    if (!opt) return { error: `"${label}" has no option "${cmd.value}".` };
    set(opt.value);
    return { ok: true };
  }
  if (cmd.do === 'check') {
    const is = el.matches('input') ? el.checked : el.getAttribute('aria-checked') === 'true';
    if (is !== !!cmd.on) el.click();
    return { ok: true };
  }
  return { error: `Unknown: ${cmd.do}` };
}

module.exports = { FINAL, STEP, enterSends, look, touch };
