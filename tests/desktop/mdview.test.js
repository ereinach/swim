'use strict';
/* The helpers of the Markdown viewer that need no page (swim/web/mdview.js): the blocks of a source, what is on screen
   written back as Markdown, and what a note tells the agent. The nodes here are stand-ins for the page's. */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '../../swim/web/mdview.js'), 'utf8').split('const MDPIC')[0];
const T = new Function(`${src}; return { mdNoteId, mdNoteSent, mdNoteReply, mdNoteDone, mdShuffle, mdBlocks, mdInline, mdOfBlock, mdPlace, docNoteMd, docEditText };`)();
const txt = (s) => ({ nodeType: 3, nodeValue: s, textContent: s });
const el = (tag, kids = [], attrs = {}) => ({ nodeType: 1, tagName: tag, childNodes: kids.map((k) => (typeof k === 'string' ? txt(k) : k)), dataset: attrs.dataset || {},
  getAttribute: (k) => attrs[k] || null, get textContent() { return this.childNodes.map((c) => c.textContent).join(''); } });

test('blocks: cut at blank lines, a code fence whole, a heading and a list on their own', () => {
  const b = T.mdBlocks('# Title\n\npara one\nstill\n\n```js\na\n\nb\n```\n\nlast');
  assert.deepStrictEqual(b.map((x) => [x.a, x.b]), [[1, 1], [3, 4], [6, 10], [12, 12]]);
  const c = T.mdBlocks('## T\nintro\n- a\n  more\n- b\n1. one\n> said\nend');
  assert.deepStrictEqual(c.map((x) => [x.kind, x.a, x.b]), [['h', 1, 1], ['p', 2, 2], ['ul', 3, 5], ['ol', 6, 6], ['q', 7, 7], ['p', 8, 8]]);
});
test('what is on screen is written back as Markdown', () => {
  const para = el('P', ['A ', el('B', ['bold']), ' and ', el('EM', ['soft ']), el('CODE', ['x.y']), el('BR'), 'next ', el('A', ['site'], { href: 'https://a.b' }), el('BR')]);
  assert.strictEqual(T.mdOfBlock(para), 'A **bold** and *soft* `x.y`\nnext [site](https://a.b)');
  assert.strictEqual(T.mdOfBlock(el('H2', ['A title', el('BR')])), '## A title');
  assert.strictEqual(T.mdOfBlock(el('UL', [el('LI', ['one']), el('LI', [el('STRONG', ['two'])])])), '- one\n- **two**');
  assert.strictEqual(T.mdOfBlock(el('OL', [el('LI', ['one']), el('LI', ['two', el('BR')])])), '1. one\n2. two');
  assert.strictEqual(T.mdOfBlock(el('BLOCKQUOTE', ['said', el('BR'), 'twice'])), '> said\n> twice');
  assert.strictEqual(T.mdOfBlock(el('P', [el('A', ['the call'], { href: '#', dataset: { cite: 'swim:call/1#2' } })])), '[the call](swim:call/1#2)');
  assert.strictEqual(T.mdOfBlock({ _raw: true, _src: '| a |\n|---|' }), '| a |\n|---|');
  assert.strictEqual(T.mdOfBlock(el('P', [el('BR')])), '');
});
test('shuffled letters keep their kind, the spaces and the marks, and the first ones settled', () => {
  const s = 'Lambi Légal inc., 400 av.', out = T.mdShuffle(s, 6);
  assert.strictEqual(out.length, s.length);
  assert.strictEqual(out.slice(0, 6), 'Lambi ');
  assert.strictEqual(out.replace(/\p{L}/gu, 'a').replace(/\d/g, '0'), s.replace(/\p{L}/gu, 'a').replace(/\d/g, '0'));
  assert.match(out[6], /[A-Z]/);
  assert.strictEqual(T.mdShuffle(s, 99), s);
});
test('a place is told in lines', () => {
  assert.strictEqual(T.mdPlace({ kind: 'between', after: 4, before: 6 }), 'between line 4 and line 6');
  assert.strictEqual(T.mdPlace({ kind: 'text', a: 2, b: 5 }), 'lines 2 to 5');
  assert.strictEqual(T.mdPlace({ kind: 'at', a: 2, b: 3 }), 'at line 2');
});
test('an edit names the file, the place, and says to change nothing else and keep the style', () => {
  const t = T.docEditText('docs/a.md', { kind: 'text', a: 1, b: 1, quote: 'Long title', passage: '# Long title' }, 'shorten it');
  assert.match(t, /`docs\/a\.md`, line 1/);
  assert.match(t, /Change nothing else/);
  assert.match(t, /Keep the style of the text as it is/);
  assert.match(t, /What I selected: “Long title”/);
  assert.match(t, /> # Long title/);
  assert.match(t, /shorten it/);
  assert.match(T.docEditText('a.md', { kind: 'between', after: 3, before: 5, passage: '' }, 'a diagram'), /Insert something between line 3 and line 5/);
});
test('an annotation tells the file, the place and the passage', () => {
  const t = T.docNoteMd({ title: 'a.md', path: 'a.md', anchor: { kind: 'text', a: 1, b: 1, quote: 'Long title', passage: '# Long title' } }, 'too long');
  assert.match(t, /too long/);
  assert.match(t, /File: `a\.md`/);
  assert.match(t, /Selected text: “Long title”/);
});
test('a note is sent once a message carries it, answered by a line of a reply, done once its passage changed', () => {
  const id = T.mdNoteId(() => 0.5);
  assert.match(id, /^n-[a-z0-9]{6}$/);
  const msgs = [{ role: 'user', text: 'see my notes', files: [{ id: 'u1', name: `annotation-${id}.md` }] }];
  assert.strictEqual(T.mdNoteSent(msgs, id), true);
  assert.strictEqual(T.mdNoteSent(msgs, 'n-other1'), false);
  assert.strictEqual(T.mdNoteReply(msgs, id), '');
  msgs.push({ role: 'agent', text: `Done.\n\n> **Note ${id}:** "Droit" is the term the law uses.\n\nNote n-other1: no` });
  assert.strictEqual(T.mdNoteReply(msgs, id), '"Droit" is the term the law uses.');
  msgs.push({ role: 'agent', text: `Note \`${id}\`: changed my mind` });
  assert.strictEqual(T.mdNoteReply(msgs, id), 'changed my mind');
  assert.match(T.docNoteMd({ title: 'a.md', path: 'a.md', nid: id, anchor: { kind: 'at', a: 1, b: 1, passage: 'x' } }, 'why?'), new RegExp('`Note ' + id + ':`'));
  assert.match(T.docEditText('a.md', { kind: 'at', a: 1, b: 1, passage: 'x' }, 'shorter', id), new RegExp('`Note ' + id + ':`'));
  const text = '# T\n\none\n\ntwo\n';
  assert.strictEqual(T.mdNoteDone({ kind: 'text', passage: 'one' }, text), false);
  assert.strictEqual(T.mdNoteDone({ kind: 'text', passage: 'one' }, text.replace('one', 'uno')), true);
  const gap = { kind: 'between', after: 3, before: 5, ctx: 'one\n\ntwo' };
  assert.strictEqual(T.mdNoteDone(gap, text), false);
  assert.strictEqual(T.mdNoteDone(gap, '# T\n\none\n\nnew\n\ntwo\n'), true);
  const end = { kind: 'between', after: 5, before: 6, ctx: 'two\n', end: true };
  assert.strictEqual(T.mdNoteDone(end, text), false);
  assert.strictEqual(T.mdNoteDone(end, text + '\nthree\n'), true);
});
