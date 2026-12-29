'use strict';
/* The writer's helpers that need no page (swim/web/mailwriter.js): what a paste keeps, addresses as written, the
   suggestions for what is typed, what a mailbox would refuse, a step's text made HTML. */
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '../../swim/web/mailwriter.js'), 'utf8').split('/* ------------------------------------------------------------------ the page */')[0];
const T = new Function(`${src}; return { mwClean, mwAddrs, mwAddr, mwRank, mwTooBig, mwHtmlOf, mwHasText, MW_ACTS, mwForgot, mwMark };`)();

test('a paste keeps simple formatting and nothing else', () => {
  assert.strictEqual(T.mwClean('<p style="color:red" onclick="x()">Hi <strong>Jo</strong></p><script>alert(1)</script><!-- c -->'), '<p>Hi <b>Jo</b></p>');
  assert.strictEqual(T.mwClean('<span class="x">a</span><font>b</font><table><tr><td>c</td></tr></table>'), 'abc');
  assert.strictEqual(T.mwClean('<a href="javascript:alert(1)">no</a> <a href="https://a.b?x=1&amp;y=2" target="_blank">yes</a>'), 'no <a href="https://a.b?x=1&amp;y=2">yes</a>');
  assert.strictEqual(T.mwClean('<img src="https://track.er/p.gif" onerror="x"><img data-ref="uploads/u1/a.png" alt="A" src="/api/ws/zero/uploads/u1">'),
    '<img data-ref="uploads/u1/a.png" alt="A" src="/api/ws/zero/uploads/u1">');
  assert.strictEqual(T.mwClean('<ul><li>one<li>two</ul><blockquote>said'), '<ul><li>one<li>two</li></li></ul><blockquote>said</blockquote>');
  assert.strictEqual(T.mwClean('a < b > c'), 'a &lt; b &gt; c');
  assert.strictEqual(T.mwClean('<style>p{color:red}</style><u>u</u><em>e</em>'), '<u>u</u><i>e</i>');
});

test('addresses as written, one each', () => {
  assert.deepStrictEqual(T.mwAddrs('Jane Doe <jane@x.com>, bob@y.org; not an address\n"Al, B" <al@z.io>'),
    [{ name: 'Jane Doe', address: 'jane@x.com' }, { name: '', address: 'bob@y.org' }, { name: 'Al, B', address: 'al@z.io' }]);
  assert.strictEqual(T.mwAddr({ name: 'Jane', address: 'j@x.com' }), 'Jane <j@x.com>');
  assert.strictEqual(T.mwAddr({ name: '', address: 'j@x.com' }), 'j@x.com');
});

test('suggestions: a word of the name or the start of the address, in the list\'s order, none already on', () => {
  const list = [{ name: 'Hélène Roy', address: 'helene@acme.com' }, { name: 'Bob', address: 'bob@roy.org' }, { name: '', address: 'roy.k@x.com' }];
  assert.deepStrictEqual(T.mwRank(list, 'roy').map((c) => c.address), ['helene@acme.com', 'bob@roy.org', 'roy.k@x.com']);
  assert.deepStrictEqual(T.mwRank(list, 'hele').map((c) => c.address), ['helene@acme.com']);
  assert.deepStrictEqual(T.mwRank(list, 'roy', ['BOB@roy.org']).map((c) => c.address), ['helene@acme.com', 'roy.k@x.com']);
  assert.deepStrictEqual(T.mwRank(list, ''), []);
  assert.strictEqual(T.mwRank(list, 'roy', [], 1).length, 1);
});

test('what a mailbox would refuse is said first', () => {
  assert.strictEqual(T.mwTooBig([{ size: 10 * 1048576 }]), '');
  assert.match(T.mwTooBig([{ size: 10 * 1048576 }, { size: 10 * 1048576 }]), /about 27 MB/);
});

test('a step\'s text as the editor\'s HTML', () => {
  assert.strictEqual(T.mwHtmlOf('Hi <Jo>,\n\nYes.'), 'Hi &lt;Jo&gt;,<br><br>Yes.');
  assert.ok(T.mwHasText('<div>a</div>') && !T.mwHasText('<div><br></div>&nbsp;') && T.mwHasText('<img data-ref="x">'));
  assert.ok(T.MW_ACTS.length >= 5);
});

test('a file the text speaks of and none attached is said', () => {
  assert.ok(T.mwForgot('Please find the contract attached.', []));
  assert.ok(T.mwForgot('Vous trouverez le devis ci-joint', []));
  assert.ok(T.mwForgot('Voir la pièce jointe', []));
  assert.strictEqual(T.mwForgot('Please find the contract attached.', [{ name: 'c.pdf' }]), '');
  assert.strictEqual(T.mwForgot('See you Tuesday, no attachmentless words here: detached', []), '');
});
test('a suggestion marks what was typed, accents aside', () => {
  assert.strictEqual(T.mwMark('Hélène Roy', 'hele'), '<mark>Hélè</mark>ne Roy');
  assert.strictEqual(T.mwMark('a<b>@x.com', 'x'), 'a&lt;b&gt;@<mark>x</mark>.com');
  assert.strictEqual(T.mwMark('Bob', ''), 'Bob');
});
